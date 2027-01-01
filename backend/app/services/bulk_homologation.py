from sqlalchemy.orm import Session

from ..repositories.client_homologation import locked_clients, record_bulk_consent
from ..schemas.conversations import is_valid_brazilian_e164


def authorize_valid_clients(session: Session, origin: str) -> dict[str, int]:
    counts = {"total": 0, "invalidos": 0, "invalidos_desautorizados": 0, "ja_autorizados": 0, "atualizados": 0}
    for client in locked_clients(session):
        counts["total"] += 1
        if not is_valid_brazilian_e164(client.telefone_e164):
            counts["invalidos"] += 1
            if client.autorizado_mensagens_teste:
                client.autorizado_mensagens_teste = False
                record_bulk_consent(session, client, "REVOGACAO_TELEFONE_INVALIDO_LOTE_20261222", False)
                counts["invalidos_desautorizados"] += 1
            continue
        if client.homologacao and client.autorizado_mensagens_teste:
            counts["ja_autorizados"] += 1
            continue
        client.homologacao = True
        client.autorizado_mensagens_teste = True
        record_bulk_consent(session, client, origin, True)
        counts["atualizados"] += 1
    return counts
