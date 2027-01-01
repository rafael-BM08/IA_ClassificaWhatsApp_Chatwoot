import hashlib
import re
import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..models import Cliente, Conversa, Mensagem
from ..models.entities import WhatsAppEnvio, WhatsAppEvento


class ChannelGuardError(ValueError):
    pass


class WhatsAppRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def assert_local_homologation_role(self, database: str, port: int) -> None:
        """Allow the one-recipient test only on a local, unprivileged DB role."""
        row = self.session.execute(
            text(
                "select current_database(),host(inet_server_addr()),inet_server_port(),"
                "r.rolsuper,r.rolcreatedb,r.rolcreaterole,r.rolbypassrls,"
                "has_schema_privilege(current_user,'central_av','CREATE') "
                "from pg_roles r where rolname=current_user"
            )
        ).one()
        if row != (database, "127.0.0.1", port, False, False, False, False, False):
            identity = row[:3]
            elevated = row[3:]
            raise ChannelGuardError(
                "teste WhatsApp bloqueado: esperado banco local "
                f"({database}, 127.0.0.1, {port}) sem role administrativa; "
                f"conectado ({identity[0]}, {identity[1]}, {identity[2]}), "
                "privilégios globais da role "
                f"(superuser, createdb, createrole, bypassrls, schema_create)={elevated}"
            )

    def assert_isolated_role(self) -> None:
        row = self.session.execute(
            text(
                "select current_database(),inet_server_port(),r.rolsuper,r.rolcreatedb,r.rolcreaterole,r.rolbypassrls,has_schema_privilege(current_user,'central_av','CREATE') from pg_roles r where rolname=current_user"
            )
        ).one()
        if row != (
            "central_comercial_av_teste_e10",
            55432,
            False,
            False,
            False,
            False,
            False,
        ):
            raise ChannelGuardError(
                "canal exige banco isolado e conta de aplicação sem privilégios administrativos"
            )

    def lock(self, key: str) -> None:
        lock_id = int.from_bytes(hashlib.sha256(key.encode()).digest()[:8], signed=True)
        self.session.execute(
            text("select pg_advisory_xact_lock(:key)"), {"key": lock_id}
        )

    def client(self, phone: str) -> Cliente | None:
        return self.session.scalar(
            select(Cliente).where(Cliente.telefone_e164 == phone).with_for_update()
        )

    def authorized_test_recipient_count(self) -> int:
        """Count active, opted-in homologation contacts for the status panel."""
        return int(
            self.session.scalar(
                select(func.count(Cliente.id)).where(
                    Cliente.ativo.is_(True),
                    Cliente.homologacao.is_(True),
                    Cliente.autorizado_mensagens_teste.is_(True),
                )
            )
            or 0
        )

    def is_authorized_test_recipient(self, phone: str) -> bool:
        return self.session.scalar(
            select(Cliente.id).where(
                Cliente.telefone_e164 == phone,
                Cliente.ativo.is_(True),
                Cliente.homologacao.is_(True),
                Cliente.autorizado_mensagens_teste.is_(True),
            )
        ) is not None

    def authorized_test_client(self, phone: str) -> Cliente | None:
        """Resolve a WhatsApp sender to one opted-in contact, including BR 9-digit variants."""
        if not isinstance(phone, str) or not phone.startswith("+"):
            return None
        eligible = (
            Cliente.ativo.is_(True),
            Cliente.homologacao.is_(True),
            Cliente.autorizado_mensagens_teste.is_(True),
            Cliente.bloqueado.is_(False),
        )
        exact = self.session.scalar(
            select(Cliente).where(Cliente.telefone_e164 == phone).with_for_update()
        )
        if exact is not None:
            is_eligible = (
                exact.ativo
                and exact.homologacao
                and exact.autorizado_mensagens_teste
                and not exact.bloqueado
            )
            return exact if is_eligible else None

        variants = {phone}
        if re.fullmatch(r"\+55\d{2}9\d{8}", phone):
            variants.add(phone[:5] + phone[6:])
        elif re.fullmatch(r"\+55\d{2}\d{8}", phone):
            variants.add(phone[:5] + "9" + phone[5:])
        matches = list(
            self.session.scalars(
                select(Cliente)
                .where(Cliente.telefone_e164.in_(variants - {phone}), *eligible)
                .with_for_update()
            )
        )
        return matches[0] if len(matches) == 1 else None

    def message_by_origin(self, origin: str) -> Mensagem | None:
        return self.session.scalar(select(Mensagem).where(Mensagem.origem_id == origin))

    def conversation(self, client_id: uuid.UUID) -> Conversa:
        current = self.session.scalar(
            select(Conversa)
            .where(
                Conversa.cliente_id == client_id,
                Conversa.estado.not_in(["FINALIZADO", "NAO_CONTATAR"]),
            )
            .order_by(Conversa.updated_at.desc())
            .limit(1)
        )
        if current is None:
            current = Conversa(cliente_id=client_id, estado="AGUARDANDO_RESPOSTA")
            self.session.add(current)
            self.session.flush()
        return current

    def delivery(self, key: str) -> WhatsAppEnvio | None:
        return self.session.scalar(
            select(WhatsAppEnvio).where(WhatsAppEnvio.chave == key)
        )

    def event(self, key: str) -> WhatsAppEvento | None:
        return self.session.scalar(
            select(WhatsAppEvento).where(WhatsAppEvento.chave == key)
        )

    def next_job(self) -> WhatsAppEvento | None:
        return self.session.scalar(
            select(WhatsAppEvento)
            .where(
                WhatsAppEvento.tipo == "ENTRADA",
                WhatsAppEvento.estado == "PENDENTE_CLASSIFICACAO",
            )
            .order_by(WhatsAppEvento.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )

    def locked_conversation(self, conversation_id: uuid.UUID) -> Conversa | None:
        return self.session.scalar(
            select(Conversa).where(Conversa.id == conversation_id).with_for_update()
        )

    def channel_last_incoming(
        self, conversation_id: uuid.UUID, mode: str
    ) -> WhatsAppEvento | None:
        return self.session.scalar(
            select(WhatsAppEvento)
            .join(Mensagem, Mensagem.id == WhatsAppEvento.mensagem_id)
            .where(
                Mensagem.conversa_id == conversation_id,
                Mensagem.modo == mode,
                WhatsAppEvento.tipo == "ENTRADA",
            )
            .order_by(WhatsAppEvento.ocorrido_em.desc())
            .limit(1)
        )

    def delivery_external(self, external_id: str) -> WhatsAppEnvio | None:
        return self.session.scalar(
            select(WhatsAppEnvio)
            .where(WhatsAppEnvio.externo_id == external_id)
            .with_for_update()
        )

    def status_events(self, external_id: str) -> list[WhatsAppEvento]:
        return list(
            self.session.scalars(
                select(WhatsAppEvento)
                .where(
                    WhatsAppEvento.externo_id == external_id,
                    WhatsAppEvento.tipo == "STATUS",
                )
                .order_by(WhatsAppEvento.ocorrido_em)
            )
        )

    def uncertain_delivery(
        self,
        conversation_id: uuid.UUID,
        exclude_message_id: uuid.UUID | None = None,
    ) -> bool:
        query = (
            select(WhatsAppEnvio.id)
            .join(Mensagem, Mensagem.id == WhatsAppEnvio.mensagem_id)
            .where(
                Mensagem.conversa_id == conversation_id,
                WhatsAppEnvio.estado.in_(["SOLICITADO", "INCERTO"]),
            )
        )
        if exclude_message_id is not None:
            query = query.where(Mensagem.id != exclude_message_id)
        return self.session.scalar(query.limit(1)) is not None
