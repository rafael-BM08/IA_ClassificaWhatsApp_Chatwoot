import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, func, or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..api.security import (
    SessionContext,
    authenticate_admin,
    cleanup_key,
    clear_cleanup_failures,
    clear_login_failures,
    create_session,
    enforce_cleanup_limit,
    enforce_login_limit,
    login_key,
    record_cleanup_failure,
    record_login_failure,
    require_campaign_session,
    require_role,
    require_session,
    revoke_session,
    revoke_user_sessions,
    set_campaign_session_cookies,
    set_session_cookies,
)
from ..config import get_settings
from ..core.enums import CampaignStatus, ConversationState, InterestCategory
from ..core.state_machine import apply_classification, transition
from ..db.session import get_session
from ..integrations.forca_vendas import ForcaVendasClient, ForcaVendasError
from ..models import (
    Atendimento,
    Campanha,
    CampanhaAgendamento,
    CampanhaAgendamentoDestinatario,
    CampanhaDestinatario,
    CampanhaImagem,
    CampanhaItem,
    ClassificacaoIA,
    ClassificacaoRevisao,
    Cliente,
    Conversa,
    HistoricoEvento,
    IntegracaoSincronizacao,
    Mensagem,
    Oferta,
    PendenciaPromocional,
    Produto,
    ProdutoEstoque,
    Usuario,
)
from ..repositories.message_authors import author_names, record_author
from ..schemas.catalog import (
    CampanhaComporCreate,
    CampanhaCreate,
    CampanhaDestinatarioCreate,
    CampanhaDestinatarioRead,
    CampanhaDetalhesRead,
    CampanhaItemCreate,
    CampanhaItemRead,
    CampanhaListRead,
    CampanhaPreviewCreate,
    CampanhaPreviewRead,
    CampanhaRead,
    CampanhaUpdate,
    OfertaCreate,
    OfertaMargemCreate,
    OfertaMargemRead,
    OfertaRead,
    OfertaUpdate,
    ProdutoAdminRead,
    ProdutoCampanhaRead,
    ProdutoCreate,
    ProdutoCustoFilialRead,
    ProdutoRead,
    ProdutoUpdate,
)
from ..schemas.conversations import (
    AdminLogin,
    ClassificacaoPendenteRead,
    ClassificacaoRead,
    ClassificacaoRequest,
    ClassificacaoRevisaoCreate,
    ClassificacaoRevisaoRead,
    ClienteCreate,
    ClienteRead,
    ClienteUpdate,
    ContextoCampanhaRead,
    ContextoComercialRead,
    ContextoProdutoRead,
    ConversaCreate,
    ConversaListRead,
    ConversaRead,
    ManualHumanForwardCreate,
    MensagemCreate,
    MensagemRead,
    PasswordChange,
    PendenciaPromocionalRead,
    PendenciaResolucaoCreate,
    UsuarioCreate,
    UsuarioRead,
    UsuarioStatusUpdate,
)
from ..schemas.maintenance import (
    HomologationCleanupPreview,
    HomologationCleanupRequest,
    HomologationCleanupResult,
)
from ..services.campaign_dispatch import dispatch_campaign
from ..services.campaign_images import CampaignImageError, create_image_campaign
from ..services.campaign_lifecycle import campaign_block_reason, validate_window
from ..services.campaign_management import (
    CampaignManagementError,
    archive_campaign,
    update_campaign,
)
from ..services.campaign_schedule import (
    create_scheduled_image,
    schedule_status,
    stop_schedule,
)
from ..services.campaigns import (
    CampaignCompositionItem,
    compose_campaign_message,
    snapshot_item,
)
from ..services.classification_flow import classify_persisted
from ..services.client_deletion import ClientDeletionConflict, delete_client
from ..services.forca_vendas_sync import ForcaVendasDataError, synchronize_forca_vendas
from ..services.maintenance import execute as execute_homologation_cleanup
from ..services.maintenance import preview as preview_homologation_cleanup
from ..services.offer_margin import (
    arredondar_margem,
    margem_apresentada,
    politica_oferta,
)
from ..services.pendencias_promocionais import (
    PendingResolutionError,
    campaign_simulation_block_reason,
    campaign_simulation_block_reasons,
    create_for_incoming_message,
    resolve_for_classification,
    resolve_pending,
)
from ..services.users import (
    UserDeletionError,
    change_password,
    create_user,
    delete_user,
    find_by_username,
    mark_login,
    user_deletion_schema_ready,
    verify_password,
)
from ..services.whatsapp import ChannelError


def _forward_to_human(conversa: Conversa, actor: str, session: Session, reason: str) -> None:
    current = ConversationState(conversa.estado)
    if current == ConversationState.PROMOCAO_ENVIADA:
        current = transition(current, ConversationState.AGUARDANDO_RESPOSTA)
    if current != ConversationState.AGUARDANDO_HUMANO:
        conversa.estado = transition(current, ConversationState.AGUARDANDO_HUMANO).value
    session.add(HistoricoEvento(conversa_id=conversa.id, evento="ENCAMINHAMENTO_HUMANO_MANUAL", origem="USUARIO", detalhes=f"{actor}: {reason}"))


def _ensure_conversation_access(conversa: Conversa, context: SessionContext) -> None:
    if context.role == "ADMINISTRADOR":
        return
    if context.role != "VENDEDOR" or not context.user_id:
        raise HTTPException(status_code=403, detail="operador não autorizado")
    seller_id = uuid.UUID(context.user_id)
    state = ConversationState(conversa.estado)
    actionable = {
        ConversationState.INTERESSE_DETECTADO,
        ConversationState.AGUARDANDO_HUMANO,
    }
    if state in actionable and conversa.vendedor_id in {None, seller_id}:
        return
    if state == ConversationState.ATENDIMENTO_HUMANO and conversa.vendedor_id == seller_id:
        return
    raise HTTPException(status_code=404, detail="conversa não encontrada")

auth_router = APIRouter(tags=["autenticacao"])
router = APIRouter(dependencies=[Depends(require_session)])
admin_only = [Depends(require_role("ADMINISTRADOR"))]
campaign_operator_only = [Depends(require_role("ADMINISTRADOR", "VENDEDOR"))]
operator_only = [Depends(require_role("ADMINISTRADOR", "VENDEDOR"))]


@router.get("/admin/maintenance/homologation", response_model=HomologationCleanupPreview, dependencies=admin_only, tags=["manutencao"])
def homologation_cleanup_preview(session: Session = Depends(get_session)) -> dict[str, object]:
    return preview_homologation_cleanup(session)


@router.post("/admin/maintenance/homologation", response_model=HomologationCleanupResult, dependencies=admin_only, tags=["manutencao"])
def homologation_cleanup(
    payload: HomologationCleanupRequest,
    request: Request,
    context: SessionContext = Depends(require_role("ADMINISTRADOR")),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    if not context.user_id:
        raise HTTPException(status_code=403, detail="a limpeza exige um administrador cadastrado")
    key = cleanup_key(request, context.user_id)
    enforce_cleanup_limit(key)
    try:
        result = execute_homologation_cleanup(session, administrator_id=context.user_id, password=payload.password, confirmation=payload.confirmation)
    except HTTPException as exc:
        if exc.status_code in {403, 422}:
            record_cleanup_failure(key)
        raise
    clear_cleanup_failures(key)
    return result


@auth_router.post("/login")
def login(request: Request, payload: AdminLogin, response: Response, session: Session = Depends(get_session)) -> dict[str, str]:
    if payload.token:
        authenticate_admin(payload.token)
        context = SessionContext(user_id=None, username=None, name=None, role="ADMINISTRADOR")
    else:
        if not payload.username or not payload.password:
            raise HTTPException(status_code=422, detail="usuário e senha são obrigatórios")
        key = login_key(request, payload.username)
        enforce_login_limit(key)
        user = find_by_username(session, payload.username)
        if user is None or not user.ativo or user.tipo_usuario not in {"ADMINISTRADOR", "VENDEDOR"} or not verify_password(payload.password, user.senha_hash):
            record_login_failure(key)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="usuário ou senha inválidos")
        clear_login_failures(key)
        mark_login(user, session)
        context = SessionContext(user_id=str(user.id), username=user.nome_usuario, name=user.nome, role=user.tipo_usuario, must_change_password=user.troca_senha_obrigatoria)
    session_id, csrf_token = create_session(context)
    set_session_cookies(response, session_id, csrf_token)
    return {"status": "autenticado"}


@auth_router.post("/logout", dependencies=[Depends(require_session)])
def logout(response: Response, session_id: str | None = Cookie(default=None, alias="ccav_session")) -> dict[str, str]:
    revoke_session(session_id)
    response.delete_cookie("ccav_session", path="/")
    response.delete_cookie("ccav_csrf", path="/")
    return {"status": "encerrado"}


@auth_router.get("/me", dependencies=[Depends(require_session)])
def current_session(context: SessionContext = Depends(require_session)) -> dict[str, str | bool | None]:
    return {"status": "autenticado", "user_id": context.user_id, "nome": context.name, "nome_usuario": context.username, "tipo_usuario": context.role, "troca_senha_obrigatoria": context.must_change_password}


@auth_router.post("/campaigns/login")
def campaigns_login(request: Request, payload: AdminLogin, response: Response, session: Session = Depends(get_session)) -> dict[str, str]:
    if not payload.username or not payload.password:
        raise HTTPException(status_code=422, detail="usuário e senha são obrigatórios")
    key = login_key(request, payload.username)
    enforce_login_limit(key)
    user = find_by_username(session, payload.username)
    if user is None or not user.ativo or user.tipo_usuario not in {"ADMINISTRADOR", "VENDEDOR"} or not verify_password(payload.password, user.senha_hash):
        record_login_failure(key)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="usuário ou senha inválidos")
    clear_login_failures(key)
    mark_login(user, session)
    session_id, csrf_token = create_session(SessionContext(user_id=str(user.id), username=user.nome_usuario, name=user.nome, role=user.tipo_usuario, must_change_password=user.troca_senha_obrigatoria))
    set_campaign_session_cookies(response, session_id, csrf_token)
    return {"status": "autenticado"}


@auth_router.get("/campaigns/me")
def campaigns_me(context: SessionContext = Depends(require_campaign_session)) -> dict[str, str | bool | None]:
    return {"status": "autenticado", "user_id": context.user_id, "nome": context.name, "nome_usuario": context.username, "tipo_usuario": context.role, "troca_senha_obrigatoria": context.must_change_password}


@auth_router.post("/campaigns/logout")
def campaigns_logout(response: Response, session_id: str | None = Cookie(default=None, alias="ccav_campaign_session"), context: SessionContext = Depends(require_campaign_session)) -> dict[str, str]:
    revoke_session(session_id)
    response.delete_cookie("ccav_campaign_session", path="/")
    response.delete_cookie("ccav_campaign_csrf", path="/")
    return {"status": "encerrado"}


@auth_router.post("/trocar-senha", dependencies=[Depends(require_session)])
def change_own_password(
    payload: PasswordChange,
    response: Response,
    context: SessionContext = Depends(require_session),
    session: Session = Depends(get_session),
) -> dict[str, str]:
    if not context.user_id:
        raise HTTPException(status_code=403, detail="a troca de senha exige usuário individual")
    user = session.get(Usuario, uuid.UUID(context.user_id))
    if user is None or not user.ativo:
        raise HTTPException(status_code=403, detail="usuário indisponível")
    try:
        change_password(user, payload.senha_atual, payload.nova_senha, session)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    session_id, csrf_token = create_session(SessionContext(user_id=str(user.id), username=user.nome_usuario, name=user.nome, role=user.tipo_usuario or "VENDEDOR"))
    set_session_cookies(response, session_id, csrf_token)
    return {"status": "senha_alterada"}


@router.get("/usuarios", response_model=list[UsuarioRead], dependencies=admin_only, tags=["usuarios"])
def list_usuarios(session: Session = Depends(get_session)) -> list[Usuario]:
    query = select(Usuario).order_by(Usuario.nome)
    if user_deletion_schema_ready(session):
        query = query.where(Usuario.excluido_em.is_(None))
    return list(session.scalars(query))


@router.post("/usuarios", response_model=UsuarioRead, status_code=status.HTTP_201_CREATED, dependencies=admin_only, tags=["usuarios"])
def create_usuario(payload: UsuarioCreate, session: Session = Depends(get_session)) -> Usuario:
    try:
        return create_user(session, payload)
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="nome de usuário ou e-mail já cadastrado") from exc


@router.patch("/usuarios/{usuario_id}/status", response_model=UsuarioRead, dependencies=admin_only, tags=["usuarios"])
def update_usuario_status(usuario_id: uuid.UUID, payload: UsuarioStatusUpdate, session: Session = Depends(get_session)) -> Usuario:
    user = session.get(Usuario, usuario_id)
    if user is None or (user_deletion_schema_ready(session) and user.excluido_em is not None):
        raise HTTPException(status_code=404, detail="usuário não encontrado")
    user.ativo = payload.ativo
    session.commit()
    if not payload.ativo:
        revoke_user_sessions(str(usuario_id))
    session.refresh(user)
    return user


@router.delete("/usuarios/{usuario_id}", dependencies=admin_only, tags=["usuarios"])
def delete_usuario(
    usuario_id: uuid.UUID,
    context: SessionContext = Depends(require_session),
    session: Session = Depends(get_session),
) -> dict[str, str]:
    if context.user_id is None:
        raise HTTPException(status_code=403, detail="a exclusão exige administrador individual")
    if not user_deletion_schema_ready(session):
        raise HTTPException(status_code=503, detail="aplique a migration 0015 para habilitar a exclusão de usuários")
    try:
        delete_user(session, usuario_id, uuid.UUID(context.user_id))
    except UserDeletionError as exc:
        code = 404 if str(exc) == "usuário não encontrado" else 409
        raise HTTPException(status_code=code, detail=str(exc)) from exc
    revoke_user_sessions(str(usuario_id))
    return {"status": "excluido"}


def _cliente_read(
    cliente: Cliente, reason: str | None
) -> ClienteRead:
    return ClienteRead.model_validate(cliente).model_copy(
        update={
            "elegivel_para_simulacao": reason is None,
            "motivo_bloqueio_simulacao": reason,
        }
    )


def _campaign_for_context(
    session: Session, campaign_id: uuid.UUID, context: SessionContext
) -> Campanha:
    campaign = session.get(Campanha, campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="campanha não encontrada")
    if context.role == "VENDEDOR" and (
        context.user_id is None
        or campaign.responsavel_id != uuid.UUID(context.user_id)
    ):
        raise HTTPException(status_code=404, detail="campanha não encontrada")
    return campaign


@router.post("/clientes", response_model=ClienteRead, status_code=status.HTTP_201_CREATED, dependencies=admin_only, tags=["clientes"])
def create_cliente(payload: ClienteCreate, session: Session = Depends(get_session)) -> ClienteRead:
    if not get_settings().homologation_enabled:
        raise HTTPException(status_code=503, detail="homologação desabilitada")
    cliente = Cliente(**payload.model_dump())
    session.add(cliente)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="telefone ou identificador externo já cadastrado") from exc
    session.refresh(cliente)
    return _cliente_read(
        cliente, campaign_simulation_block_reason(session, cliente)
    )


@router.get("/clientes", response_model=list[ClienteRead], dependencies=admin_only, tags=["clientes"])
def list_clientes(session: Session = Depends(get_session)) -> list[ClienteRead]:
    clients = list(session.scalars(select(Cliente).order_by(Cliente.nome)))
    reasons = campaign_simulation_block_reasons(session, clients)
    return [
        _cliente_read(client, reasons[client.id])
        for client in clients
    ]


@router.get(
    "/campanhas/clientes-disponiveis",
    response_model=list[ClienteRead],
    dependencies=campaign_operator_only,
    tags=["campanhas"],
)
def list_campaign_clients(session: Session = Depends(get_session)) -> list[ClienteRead]:
    clients = list(session.scalars(select(Cliente).order_by(Cliente.nome)))
    reasons = campaign_simulation_block_reasons(session, clients)
    return [
        _cliente_read(client, reasons[client.id])
        for client in clients
    ]


@router.patch("/clientes/{cliente_id}", response_model=ClienteRead, dependencies=admin_only, tags=["clientes"])
def update_cliente(cliente_id: uuid.UUID, payload: ClienteUpdate, session: Session = Depends(get_session)) -> ClienteRead:
    cliente = session.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    for key, value in payload.model_dump().items():
        setattr(cliente, key, value)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="telefone já cadastrado") from exc
    session.refresh(cliente)
    return _cliente_read(
        cliente, campaign_simulation_block_reason(session, cliente)
    )


@router.patch("/clientes/{cliente_id}/desativar", response_model=ClienteRead, dependencies=admin_only, tags=["clientes"])
def deactivate_cliente(cliente_id: uuid.UUID, session: Session = Depends(get_session)) -> Cliente:
    cliente = session.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    cliente.ativo = False
    session.commit()
    session.refresh(cliente)
    return cliente


@router.delete("/clientes/{cliente_id}", dependencies=admin_only, tags=["clientes"])
def delete_cliente(cliente_id: uuid.UUID, session: Session = Depends(get_session)) -> dict[str, str]:
    try:
        deleted = delete_client(session, cliente_id)
    except ClientDeletionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    return {"status": "excluido"}


@router.post("/conversas", response_model=ConversaRead, status_code=status.HTTP_201_CREATED, dependencies=admin_only, tags=["conversas"])
def create_conversa(payload: ConversaCreate, session: Session = Depends(get_session)) -> Conversa:
    if session.get(Cliente, payload.cliente_id) is None:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    conversa = Conversa(cliente_id=payload.cliente_id, estado=payload.estado.value)
    session.add(conversa)
    session.commit()
    session.refresh(conversa)
    return conversa


@router.get("/conversas/revisao", response_model=list[ClassificacaoPendenteRead], dependencies=admin_only, tags=["ia"])
def list_classification_review_queue(session: Session = Depends(get_session)) -> list[dict[str, object]]:
    reviewed = select(ClassificacaoRevisao.classificacao_id).where(ClassificacaoRevisao.classificacao_id == ClassificacaoIA.id).exists()
    rows = session.execute(select(ClassificacaoIA, Mensagem.conteudo).join(Mensagem, Mensagem.id == ClassificacaoIA.mensagem_id, isouter=True).where(ClassificacaoIA.requer_revisao, ~reviewed).order_by(ClassificacaoIA.created_at)).all()
    return [{"id": classification.id, "conversa_id": classification.conversa_id, "mensagem_id": classification.mensagem_id, "categoria": classification.categoria, "requer_revisao": classification.requer_revisao, "created_at": classification.created_at, "mensagem": message} for classification, message in rows]


@router.get("/conversas/pendencias-promocionais", response_model=list[PendenciaPromocionalRead], dependencies=admin_only, tags=["ia"])
def list_promotional_pending_queue(session: Session = Depends(get_session)) -> list[dict[str, object]]:
    category = select(ClassificacaoIA.categoria).where(ClassificacaoIA.mensagem_id == PendenciaPromocional.mensagem_id).order_by(desc(ClassificacaoIA.created_at)).limit(1).scalar_subquery()
    classification_id = select(ClassificacaoIA.id).where(ClassificacaoIA.mensagem_id == PendenciaPromocional.mensagem_id).order_by(desc(ClassificacaoIA.created_at)).limit(1).scalar_subquery()
    rows = session.execute(select(PendenciaPromocional, Cliente.nome, Mensagem.conteudo, Conversa.estado, classification_id, category).join(Cliente, Cliente.id == PendenciaPromocional.cliente_id).join(Mensagem, Mensagem.id == PendenciaPromocional.mensagem_id).join(Conversa, Conversa.id == PendenciaPromocional.conversa_id).where(PendenciaPromocional.status == "PENDENTE").order_by(PendenciaPromocional.created_at)).all()
    return [{"id": pending.id, "cliente_id": pending.cliente_id, "conversa_id": pending.conversa_id, "mensagem_id": pending.mensagem_id, "status": pending.status, "motivo": pending.motivo, "created_at": pending.created_at, "updated_at": pending.updated_at, "conversa_estado": state, "resolvida_em": pending.resolvida_em, "responsavel_id": pending.responsavel_id, "justificativa": pending.justificativa, "cliente_nome": name, "mensagem": message, "classificacao_id": classification, "categoria_sugerida": suggested} for pending, name, message, state, classification, suggested in rows]


@router.post("/pendencias-promocionais/{pending_id}/resolver", tags=["ia"])
def resolve_promotional_pending(pending_id: uuid.UUID, payload: PendenciaResolucaoCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR")), session: Session = Depends(get_session)) -> dict[str, str]:
    if context.user_id is None:
        raise HTTPException(status_code=403, detail="resolução exige administrador individual")
    try:
        pending = resolve_pending(session, pending_id, payload.decisao, payload.justificativa, uuid.UUID(context.user_id), payload.versao_base)
        session.commit()
        return {"id": str(pending.id), "status": pending.status}
    except LookupError as exc:
        session.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PendingResolutionError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/conversas", response_model=list[ConversaListRead], tags=["conversas"])
def list_conversas(estado: ConversationState | None = None, arquivadas: bool = False, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> list[dict[str, object]]:
    if arquivadas and context.role != "ADMINISTRADOR":
        raise HTTPException(status_code=403, detail="consulta de arquivadas somente para administrador")
    query = select(Conversa).where(Conversa.arquivada_em.is_not(None) if arquivadas else Conversa.arquivada_em.is_(None)).order_by(Conversa.updated_at.desc())
    if estado is not None:
        query = query.where(Conversa.estado == estado.value)
    if context.role == "VENDEDOR":
        if not context.user_id:
            raise HTTPException(status_code=403, detail="vendedor sem identidade autenticada")
        seller_id = uuid.UUID(context.user_id)
        queue_states = [ConversationState.INTERESSE_DETECTADO.value, ConversationState.AGUARDANDO_HUMANO.value]
        query = query.where(or_(
            and_(Conversa.estado.in_(queue_states), or_(Conversa.vendedor_id.is_(None), Conversa.vendedor_id == seller_id)),
            and_(Conversa.estado == ConversationState.ATENDIMENTO_HUMANO.value, Conversa.vendedor_id == seller_id),
        ))
    result = []
    for conversa in session.scalars(query):
        cliente = session.get(Cliente, conversa.cliente_id)
        last_message = session.scalar(select(Mensagem).where(Mensagem.conversa_id == conversa.id).order_by(desc(Mensagem.created_at)).limit(1))
        vendedor = session.get(Usuario, conversa.vendedor_id) if conversa.vendedor_id else None
        result.append({
            "id": conversa.id,
            "cliente_id": conversa.cliente_id,
            "estado": conversa.estado,
            "vendedor_id": conversa.vendedor_id,
            "created_at": conversa.created_at,
            "updated_at": conversa.updated_at,
            "cliente_nome": cliente.nome if cliente else "Cliente indisponível",
            "cliente_telefone": cliente.telefone_e164 if cliente else "",
            "ultima_mensagem": last_message.conteudo if last_message else None,
            "ultima_mensagem_em": last_message.created_at if last_message else None,
            "vendedor_nome": vendedor.nome if vendedor else None,
        })
    return result


@router.post("/conversas/{conversa_id}/arquivar", response_model=ConversaRead, dependencies=operator_only, tags=["atendimentos"])
def archive_conversa(conversa_id: uuid.UUID, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> Conversa:
    conversa = session.scalar(select(Conversa).where(Conversa.id == conversa_id).with_for_update())
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    if not context.user_id or (context.role == "VENDEDOR" and conversa.vendedor_id != uuid.UUID(context.user_id)):
        raise HTTPException(status_code=403, detail="operador não autorizado")
    if conversa.estado != "FINALIZADO" or conversa.arquivada_em is not None:
        raise HTTPException(status_code=409, detail="somente conversas finalizadas não arquivadas podem ser arquivadas")
    conversa.arquivada_em = datetime.now(UTC)
    conversa.arquivada_por = uuid.UUID(context.user_id)
    session.add(HistoricoEvento(conversa_id=conversa.id, evento="CONVERSA_ARQUIVADA", origem="USUARIO", responsavel_id=conversa.arquivada_por))
    session.commit()
    return conversa


@router.get("/conversas/{conversa_id}", response_model=ConversaRead, tags=["conversas"])
def read_conversa(conversa_id: uuid.UUID, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> Conversa:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    _ensure_conversation_access(conversa, context)
    return conversa


@router.post("/conversas/{conversa_id}/mensagens", response_model=MensagemRead, status_code=status.HTTP_201_CREATED, dependencies=operator_only, tags=["mensagens"])
def create_mensagem(conversa_id: uuid.UUID, payload: MensagemCreate, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> MensagemRead:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    if context.role == "VENDEDOR":
        if conversa.estado != ConversationState.ATENDIMENTO_HUMANO.value or payload.direcao != "SAIDA":
            raise HTTPException(status_code=403, detail="vendedor só pode registrar mensagens durante atendimento humano")
        if conversa.vendedor_id != uuid.UUID(context.user_id):
            raise HTTPException(status_code=403, detail="atendimento não está sob responsabilidade deste vendedor")
    existing = session.scalar(select(Mensagem).where(Mensagem.origem_id == payload.origem_id))
    if existing is not None:
        return _read_existing_message(session, conversa_id, existing)
    mensagem = Mensagem(conversa_id=conversa_id, **payload.model_dump())
    session.add(mensagem)
    try:
        session.flush()
        if payload.direcao == "SAIDA" and context.user_id:
            record_author(session, mensagem, uuid.UUID(context.user_id))
        if payload.direcao == "ENTRADA":
            create_for_incoming_message(session, conversa.cliente_id, conversa_id, mensagem)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        existing = session.scalar(select(Mensagem).where(Mensagem.origem_id == payload.origem_id))
        if existing is not None:
            return _read_existing_message(session, conversa_id, existing)
        raise HTTPException(status_code=409, detail="mensagem duplicada") from exc
    session.refresh(mensagem)
    return _read_existing_message(session, conversa_id, mensagem)


def _read_existing_message(session: Session, conversation_id: uuid.UUID, message: Mensagem) -> MensagemRead:
    if message.conversa_id != conversation_id:
        raise HTTPException(status_code=409, detail="origem já utilizada em outra conversa")
    result = MensagemRead.model_validate(message)
    result.autor_nome = author_names(session, conversation_id).get(str(message.id))
    return result


@router.post("/conversas/{conversa_id}/classificar", response_model=ClassificacaoRead, dependencies=admin_only, tags=["ia"])
async def classify_message(conversa_id: uuid.UUID, payload: ClassificacaoRequest, session: Session = Depends(get_session)) -> ClassificacaoIA:
    conversa = session.get(Conversa, conversa_id)
    mensagem = session.get(Mensagem, payload.mensagem_id)
    if conversa is None or mensagem is None or mensagem.conversa_id != conversa_id:
        raise HTTPException(status_code=404, detail="conversa ou mensagem não encontrada")
    if conversa.estado in {ConversationState.ATENDIMENTO_HUMANO.value, ConversationState.FINALIZADO.value, ConversationState.NAO_CONTATAR.value}:
        raise HTTPException(status_code=409, detail="conversa não disponível para automação")
    return await classify_persisted(session, conversa, mensagem, get_settings())


@router.post("/conversas/{conversa_id}/classificacoes/{classificacao_id}/revisar", response_model=ClassificacaoRevisaoRead, dependencies=admin_only, tags=["ia"])
def review_classification(conversa_id: uuid.UUID, classificacao_id: uuid.UUID, payload: ClassificacaoRevisaoCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR")), session: Session = Depends(get_session)) -> ClassificacaoRevisao:
    conversa = session.scalar(select(Conversa).where(Conversa.id == conversa_id).with_for_update())
    classificacao = session.scalar(select(ClassificacaoIA).where(ClassificacaoIA.id == classificacao_id, ClassificacaoIA.conversa_id == conversa_id).with_for_update())
    if conversa is None or classificacao is None:
        raise HTTPException(status_code=404, detail="conversa ou classificação não encontrada")
    if conversa.estado in {ConversationState.FINALIZADO.value, ConversationState.NAO_CONTATAR.value}:
        raise HTTPException(status_code=409, detail="conversa não disponível para revisão")
    current_version = session.scalar(select(func.max(ClassificacaoRevisao.versao)).where(ClassificacaoRevisao.classificacao_id == classificacao.id)) or 0
    if payload.versao_base != current_version:
        raise HTTPException(status_code=409, detail="revisão desatualizada; recarregue a classificação antes de salvar")
    revision = ClassificacaoRevisao(classificacao_id=classificacao.id, conversa_id=conversa_id, categoria_original=classificacao.categoria, categoria_corrigida=payload.categoria_corrigida, versao=current_version + 1, justificativa=payload.justificativa, encaminhar_humano=payload.encaminhar_humano, responsavel_id=uuid.UUID(context.user_id))
    session.add(revision)
    cliente = session.get(Cliente, conversa.cliente_id)
    resolve_for_classification(session, classificacao.mensagem_id, payload.categoria_corrigida, uuid.UUID(context.user_id), payload.justificativa)
    if cliente and cliente.retencao_classificacao_id == classificacao.id:
        if payload.categoria_corrigida == InterestCategory.NAO_CONTATAR.value:
            cliente.bloqueado = True
            cliente.retencao_promocional = False
            cliente.retencao_classificacao_id = None
            session.add(HistoricoEvento(conversa_id=conversa_id, evento="BLOQUEIO_NAO_CONTATAR_CONFIRMADO", origem="USUARIO", responsavel_id=uuid.UUID(context.user_id), detalhes=payload.justificativa))
        else:
            cliente.retencao_promocional = False
            cliente.retencao_classificacao_id = None
            session.add(HistoricoEvento(conversa_id=conversa_id, evento="RETENCAO_PROMOCIONAL_LIBERADA", origem="USUARIO", responsavel_id=uuid.UUID(context.user_id), detalhes=payload.justificativa))
    elif payload.categoria_corrigida == InterestCategory.NAO_CONTATAR.value and cliente:
        cliente.bloqueado = True
    if payload.encaminhar_humano:
        _forward_to_human(conversa, context.username or "administrador", session, payload.justificativa or "revisão administrativa")
    else:
        try:
            conversa.estado = apply_classification(ConversationState(conversa.estado), payload.categoria_corrigida).value
        except ValueError as exc:
            raise HTTPException(status_code=409, detail="classificação não permite a transição atual") from exc
    session.add(HistoricoEvento(conversa_id=conversa_id, evento="CLASSIFICACAO_REVISADA", origem="USUARIO", responsavel_id=uuid.UUID(context.user_id), detalhes=payload.justificativa))
    session.commit()
    session.refresh(revision)
    return revision


@router.post("/conversas/{conversa_id}/encaminhar-humano", response_model=ConversaRead, dependencies=admin_only, tags=["atendimentos"])
def forward_conversation_manually(conversa_id: uuid.UUID, payload: ManualHumanForwardCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR")), session: Session = Depends(get_session)) -> Conversa:
    conversa = session.scalar(select(Conversa).where(Conversa.id == conversa_id).with_for_update())
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    if conversa.estado in {ConversationState.FINALIZADO.value, ConversationState.NAO_CONTATAR.value, ConversationState.ATENDIMENTO_HUMANO.value}:
        raise HTTPException(status_code=409, detail="conversa não pode ser encaminhada neste estado")
    _forward_to_human(conversa, context.username or "administrador", session, payload.motivo)
    session.commit()
    session.refresh(conversa)
    return conversa


@router.get("/conversas/{conversa_id}/mensagens", response_model=list[MensagemRead], tags=["mensagens"])
def list_mensagens(conversa_id: uuid.UUID, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> list[MensagemRead]:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    _ensure_conversation_access(conversa, context)
    names = author_names(session, conversa_id)
    history = [MensagemRead.model_validate(m) for m in session.scalars(
        select(Mensagem).where(Mensagem.conversa_id == conversa_id).order_by(Mensagem.created_at)
    )]
    for message in history:
        message.autor_nome = names.get(str(message.id))
    return history


@router.get("/conversas/{conversa_id}/classificacoes", response_model=list[ClassificacaoRead], tags=["ia"])
def list_classificacoes(conversa_id: uuid.UUID, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> list[ClassificacaoIA]:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    _ensure_conversation_access(conversa, context)
    return list(session.scalars(select(ClassificacaoIA).where(ClassificacaoIA.conversa_id == conversa_id).order_by(ClassificacaoIA.created_at.desc())))


@router.post("/conversas/{conversa_id}/assumir", response_model=ConversaRead, dependencies=operator_only, tags=["atendimentos"])
def assume_conversa(conversa_id: uuid.UUID, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> Conversa:
    conversa = session.scalar(select(Conversa).where(Conversa.id == conversa_id).with_for_update())
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    vendedor_id = uuid.UUID(context.user_id) if context.user_id else None
    if conversa.vendedor_id is not None and conversa.vendedor_id != vendedor_id:
        raise HTTPException(status_code=409, detail="conversa já assumida por outro operador")
    current = ConversationState(conversa.estado)
    if current == ConversationState.INTERESSE_DETECTADO:
        current = transition(current, ConversationState.AGUARDANDO_HUMANO)
    try:
        conversa.estado = transition(current, ConversationState.ATENDIMENTO_HUMANO).value
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="conversa não está aguardando atendimento humano") from exc
    conversa.vendedor_id = vendedor_id
    session.add(Atendimento(conversa_id=conversa_id, vendedor_id=vendedor_id, assumido_em=datetime.now(UTC)))
    session.add(HistoricoEvento(conversa_id=conversa_id, evento="TRANSFERENCIA_HUMANO", origem="USUARIO", responsavel_id=vendedor_id, detalhes=context.username))
    session.commit()
    session.refresh(conversa)
    return conversa


@router.post("/conversas/{conversa_id}/finalizar", response_model=ConversaRead, dependencies=operator_only, tags=["atendimentos"])
def finalize_conversa(conversa_id: uuid.UUID, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> Conversa:
    conversa = session.scalar(select(Conversa).where(Conversa.id == conversa_id).with_for_update())
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    if context.role == "VENDEDOR" and conversa.vendedor_id != uuid.UUID(context.user_id):
        raise HTTPException(status_code=403, detail="atendimento não está sob responsabilidade deste vendedor")
    try:
        conversa.estado = transition(ConversationState(conversa.estado), ConversationState.FINALIZADO).value
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="conversa não está em atendimento humano") from exc
    atendimento = session.scalar(select(Atendimento).where(Atendimento.conversa_id == conversa_id, Atendimento.finalizado_em.is_(None)).order_by(Atendimento.assumido_em.desc()).limit(1))
    if atendimento:
        atendimento.finalizado_em = datetime.now(UTC)
    session.add(HistoricoEvento(conversa_id=conversa_id, evento="ATENDIMENTO_FINALIZADO", origem="USUARIO", responsavel_id=uuid.UUID(context.user_id) if context.user_id else None, detalhes=context.username))
    session.commit()
    return conversa


@router.post("/produtos", response_model=ProdutoRead, status_code=status.HTTP_201_CREATED, dependencies=admin_only, tags=["produtos"])
def create_produto(payload: ProdutoCreate, session: Session = Depends(get_session)) -> Produto:
    produto = Produto(**payload.model_dump())
    session.add(produto)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="código do produto já cadastrado") from exc
    session.refresh(produto)
    return produto


@router.get("/produtos/admin", response_model=list[ProdutoAdminRead], dependencies=admin_only, tags=["produtos"])
def list_produtos_admin(session: Session = Depends(get_session)) -> list[dict[str, object]]:
    stocked_product_ids = select(ProdutoEstoque.produto_id).where(ProdutoEstoque.quantidade_disponivel > 0)
    products = list(session.scalars(
        select(Produto).where(Produto.id.in_(stocked_product_ids)).order_by(Produto.codigo)
    ))
    if not products:
        return []
    stocks = list(session.scalars(select(ProdutoEstoque).where(
        ProdutoEstoque.produto_id.in_([item.id for item in products]),
        ProdutoEstoque.quantidade_disponivel > 0,
    ).order_by(ProdutoEstoque.filial)))
    by_product: dict[uuid.UUID, list[ProdutoCustoFilialRead]] = {}
    for stock in stocks:
        by_product.setdefault(stock.produto_id, []).append(
            ProdutoCustoFilialRead(
                filial=stock.filial,
                custo_real=stock.custo_real,
                quantidade_disponivel=stock.quantidade_disponivel,
            )
        )
    return [
        {
            **ProdutoRead.model_validate(product).model_dump(),
            "custos_filiais": by_product.get(product.id, []),
        }
        for product in products
    ]


@router.get("/produtos", response_model=list[ProdutoRead], dependencies=campaign_operator_only, tags=["produtos"])
def list_produtos(session: Session = Depends(get_session)) -> list[Produto]:
    stocked_product_ids = select(ProdutoEstoque.produto_id).where(ProdutoEstoque.quantidade_disponivel > 0)
    return list(session.scalars(select(Produto).where(Produto.id.in_(stocked_product_ids)).order_by(Produto.codigo)))


@router.get("/produtos/campanha", response_model=list[ProdutoCampanhaRead], dependencies=campaign_operator_only, tags=["produtos"])
def list_produtos_campanha(session: Session = Depends(get_session)) -> list[dict[str, object]]:
    rows = session.execute(
        select(Produto, func.sum(ProdutoEstoque.quantidade_disponivel).label("estoque_disponivel"))
        .join(ProdutoEstoque, ProdutoEstoque.produto_id == Produto.id)
        .where(Produto.ativo.is_(True), ProdutoEstoque.quantidade_disponivel > 0)
        .group_by(Produto.id)
        .order_by(Produto.codigo)
    ).all()
    return [
        {**ProdutoRead.model_validate(product).model_dump(), "estoque_disponivel": estoque_disponivel}
        for product, estoque_disponivel in rows
    ]


@router.post("/integracoes/forca-vendas/sincronizar", dependencies=admin_only, tags=["integracoes"])
def sync_forca_vendas(
    context: SessionContext = Depends(require_role("ADMINISTRADOR")),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    sync_audit = IntegracaoSincronizacao(
        integracao="FORCA_VENDAS",
        status="FALHA",
        solicitada_por=uuid.UUID(context.user_id) if context.user_id else None,
    )
    try:
        summary = synchronize_forca_vendas(session, ForcaVendasClient(get_settings()))
        sync_audit.status = "SUCESSO"
        sync_audit.resumo = json.dumps(summary, ensure_ascii=False, sort_keys=True)
        session.add(sync_audit)
        session.commit()
        return {"status": "sucesso", **summary}
    except ForcaVendasError as exc:
        session.rollback()
        sync_audit.status = "FALHA"
        sync_audit.resumo = str(exc)
        session.add(sync_audit)
        session.commit()
        code = 503 if str(exc) == "token_nao_configurado" else 502
        raise HTTPException(status_code=code, detail="Falha na consulta da integração Força de Vendas; os dados locais não foram alterados.") from None
    except ForcaVendasDataError as exc:
        session.rollback()
        sync_audit.status = "FALHA"
        sync_audit.resumo = str(exc)
        session.add(sync_audit)
        session.commit()
        raise HTTPException(status_code=502, detail="A origem retornou dados inválidos; os dados locais não foram alterados.") from None
    except SQLAlchemyError:
        session.rollback()
        sync_audit.status = "FALHA"
        sync_audit.resumo = "erro_interno_sincronizacao"
        session.add(sync_audit)
        session.commit()
        raise HTTPException(status_code=500, detail="Falha interna na sincronização; consulte o suporte sem compartilhar credenciais.") from None


@router.patch("/produtos/{produto_id}/desativar", response_model=ProdutoRead, dependencies=admin_only, tags=["produtos"])
def deactivate_produto(produto_id: uuid.UUID, session: Session = Depends(get_session)) -> Produto:
    produto = session.get(Produto, produto_id)
    if produto is None:
        raise HTTPException(status_code=404, detail="produto não encontrado")
    produto.ativo = False
    session.commit()
    session.refresh(produto)
    return produto


@router.patch("/produtos/{produto_id}", response_model=ProdutoRead, dependencies=admin_only, tags=["produtos"])
def update_produto(produto_id: uuid.UUID, payload: ProdutoUpdate, session: Session = Depends(get_session)) -> Produto:
    produto = session.get(Produto, produto_id)
    if produto is None:
        raise HTTPException(status_code=404, detail="produto não encontrado")
    for key, value in payload.model_dump().items():
        setattr(produto, key, value)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="código do produto já cadastrado") from exc
    session.refresh(produto)
    return produto


def _margens_oferta(session: Session, product: Produto, preco: Decimal) -> list[OfertaMargemRead]:
    stocks = list(session.scalars(select(ProdutoEstoque).where(
        ProdutoEstoque.produto_id == product.id,
        ProdutoEstoque.quantidade_disponivel > 0,
    ).order_by(ProdutoEstoque.filial)))
    if not product.ativo or not stocks or any(stock.custo_real <= 0 for stock in stocks):
        raise HTTPException(status_code=422, detail="produto precisa estar ativo e ter estoque com custo válido")
    result: list[OfertaMargemRead] = []
    for stock in stocks:
        minimo, aprovada, regra = politica_oferta(preco, stock.custo_real, product.vencimento)
        result.append(OfertaMargemRead(
            filial=stock.filial,
            margem_percentual=arredondar_margem(margem_apresentada(preco, stock.custo_real)),
            minimo_percentual=minimo,
            aprovada=aprovada,
            regra=regra,
        ))
    return result


@router.post("/ofertas", response_model=OfertaRead, status_code=status.HTTP_201_CREATED, dependencies=campaign_operator_only, tags=["ofertas"])
def create_oferta(payload: OfertaCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> dict[str, object]:
    product = session.get(Produto, payload.produto_id)
    if product is None:
        raise HTTPException(status_code=404, detail="produto não encontrado")
    margins = _margens_oferta(session, product, payload.preco_promocional)
    if any(not margin.aprovada for margin in margins):
        raise HTTPException(status_code=422, detail="preço da oferta abaixo do mínimo permitido em uma ou mais filiais")
    if payload.validade_fim and payload.validade_inicio and payload.validade_fim < payload.validade_inicio:
        raise HTTPException(status_code=422, detail="validade final anterior à inicial")
    oferta = Oferta(**payload.model_dump())
    session.add(oferta)
    session.commit()
    session.refresh(oferta)
    return {**OfertaRead.model_validate(oferta).model_dump(), "margens_por_filial": margins}


@router.post("/ofertas/margem", response_model=list[OfertaMargemRead], dependencies=campaign_operator_only, tags=["ofertas"])
def preview_oferta_margin(payload: OfertaMargemCreate, session: Session = Depends(get_session)) -> list[OfertaMargemRead]:
    product = session.get(Produto, payload.produto_id)
    if product is None:
        raise HTTPException(status_code=404, detail="produto não encontrado")
    return _margens_oferta(session, product, payload.preco_promocional)


@router.get("/ofertas", response_model=list[OfertaRead], dependencies=campaign_operator_only, tags=["ofertas"])
def list_ofertas(produto_id: uuid.UUID | None = None, session: Session = Depends(get_session)) -> list[Oferta]:
    query = select(Oferta).order_by(Oferta.created_at.desc())
    if produto_id is not None:
        query = query.where(Oferta.produto_id == produto_id)
    return list(session.scalars(query))


@router.patch("/ofertas/{oferta_id}", response_model=OfertaRead, dependencies=admin_only, tags=["ofertas"])
def update_oferta(oferta_id: uuid.UUID, payload: OfertaUpdate, session: Session = Depends(get_session)) -> Oferta:
    oferta = session.get(Oferta, oferta_id)
    if oferta is None:
        raise HTTPException(status_code=404, detail="oferta não encontrada")
    product = session.get(Produto, oferta.produto_id)
    if product is None:
        raise HTTPException(status_code=404, detail="produto não encontrado")
    if any(not margin.aprovada for margin in _margens_oferta(session, product, payload.preco_promocional)):
        raise HTTPException(status_code=422, detail="preço da oferta abaixo do mínimo permitido em uma ou mais filiais")
    if payload.validade_fim and payload.validade_inicio and payload.validade_fim < payload.validade_inicio:
        raise HTTPException(status_code=422, detail="validade final anterior à inicial")
    for key, value in payload.model_dump().items():
        setattr(oferta, key, value)
    session.commit()
    session.refresh(oferta)
    return oferta


@router.post("/campanhas", response_model=CampanhaRead, status_code=status.HTTP_201_CREATED, dependencies=campaign_operator_only, tags=["campanhas"])
def create_campanha(payload: CampanhaCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> Campanha:
    try:
        validate_window(payload.inicio_em, payload.fim_em)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    responsible_id = uuid.UUID(context.user_id) if context.user_id else None
    campanha = Campanha(**payload.model_dump(), responsavel_id=responsible_id)
    session.add(campanha)
    session.commit()
    session.refresh(campanha)
    return campanha


@router.get("/campanhas/capacidades", dependencies=campaign_operator_only, tags=["campanhas"])
def campaign_capabilities() -> dict[str, bool]:
    return {"vigencia_e_arquivamento": True}


@router.patch("/campanhas/{campanha_id}", response_model=CampanhaRead, dependencies=campaign_operator_only, tags=["campanhas"])
def edit_campanha(campanha_id: uuid.UUID, payload: CampanhaUpdate, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> Campanha:
    campanha = _campaign_for_context(session, campanha_id, context)
    session.refresh(campanha, with_for_update=True)
    try:
        return update_campaign(session, campanha, payload, uuid.UUID(context.user_id) if context.user_id else None)
    except CampaignManagementError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.delete("/campanhas/{campanha_id}", status_code=204, dependencies=campaign_operator_only, tags=["campanhas"])
def delete_campanha(campanha_id: uuid.UUID, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> Response:
    campanha = _campaign_for_context(session, campanha_id, context)
    session.refresh(campanha, with_for_update=True)
    archive_campaign(session, campanha, uuid.UUID(context.user_id) if context.user_id else None)
    return Response(status_code=204)


class ImageCampaignCreate(BaseModel):
    imagem_base64: str | None = Field(default=None, min_length=1, max_length=4 * 1024 * 1024 + 8)
    imagens_base64: list[str] | None = Field(default=None, min_length=1, max_length=4)
    destinatarios: list[uuid.UUID] = Field(min_length=1, max_length=4)
    nome: str | None = None
    inicio_em: date | None = None
    fim_em: date | None = None


class ScheduledImageCreate(BaseModel):
    imagem_base64: str | None = Field(default=None, min_length=1, max_length=4 * 1024 * 1024 + 8)
    imagens_base64: list[str] | None = Field(default=None, min_length=1, max_length=4)
    origem_id: uuid.UUID
    inicio_em: date | None = None
    fim_em: date | None = None


@router.post("/campanhas/imagem-automatica", dependencies=[Depends(require_role("VENDEDOR"))], tags=["campanhas"])
def create_automatic_image_campaign(payload: ScheduledImageCreate, context: SessionContext = Depends(require_role("VENDEDOR")), session: Session = Depends(get_session)) -> dict[str, object]:
    try:
        validate_window(payload.inicio_em, payload.fim_em)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if context.user_id is None:
        raise HTTPException(status_code=403, detail="vendedor individual obrigatório")
    if (payload.imagem_base64 is None) == (payload.imagens_base64 is None):
        raise HTTPException(status_code=422, detail="informe de uma a quatro imagens")
    images = payload.imagens_base64 or [payload.imagem_base64]
    try:
        campaign, schedule, total = create_scheduled_image(
            session, uuid.UUID(context.user_id), images[0], payload.origem_id,
            encoded_images=images,
            inicio_em=payload.inicio_em, fim_em=payload.fim_em,
        )
    except CampaignImageError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"campanha": CampanhaRead.model_validate(campaign).model_dump(mode="json"), "preparadas": 0, "agendamento_id": str(schedule.id) if schedule else None, "destinatarios_agendados": total}


@router.get("/campanhas/imagem-automatica/status", dependencies=[Depends(require_role("VENDEDOR"))], tags=["campanhas"])
def automatic_image_campaign_status(context: SessionContext = Depends(require_role("VENDEDOR")), session: Session = Depends(get_session)) -> dict[str, object]:
    if context.user_id is None:
        raise HTTPException(status_code=403, detail="vendedor individual obrigatório")
    return schedule_status(session, uuid.UUID(context.user_id))


@router.post("/campanhas/imagem-automatica/parar", dependencies=[Depends(require_role("VENDEDOR"))], tags=["campanhas"])
def stop_automatic_image_campaign(context: SessionContext = Depends(require_role("VENDEDOR")), session: Session = Depends(get_session)) -> dict[str, str]:
    if context.user_id is None:
        raise HTTPException(status_code=403, detail="vendedor individual obrigatório")
    if not stop_schedule(session, uuid.UUID(context.user_id)):
        raise HTTPException(status_code=409, detail="nenhum agendamento ativo")
    return {"status": "PARADO"}


@router.post("/campanhas/imagem", response_model=CampanhaRead, status_code=status.HTTP_201_CREATED, dependencies=campaign_operator_only, tags=["campanhas"])
def create_image_campanha(payload: ImageCampaignCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> Campanha:
    try:
        validate_window(payload.inicio_em, payload.fim_em)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if payload.nome is not None and (not payload.nome.strip() or len(payload.nome.strip()) > 160):
        raise HTTPException(status_code=422, detail="nome da campanha inválido")
    if (payload.imagem_base64 is None) == (payload.imagens_base64 is None):
        raise HTTPException(status_code=422, detail="informe uma lista de imagens")
    try:
        return create_image_campaign(
            session,
            encoded_image=payload.imagem_base64 or payload.imagens_base64[0],
            encoded_images=payload.imagens_base64,
            recipient_ids=payload.destinatarios,
            responsible_id=uuid.UUID(context.user_id) if context.user_id else None,
            name=payload.nome,
            inicio_em=payload.inicio_em, fim_em=payload.fim_em,
        )
    except CampaignImageError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/campanhas/{campanha_id}/imagem", dependencies=campaign_operator_only, tags=["campanhas"])
def campaign_image(campanha_id: uuid.UUID, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> Response:
    campanha = _campaign_for_context(session, campanha_id, context)
    if not campanha.imagem_dados or not campanha.imagem_mime:
        raise HTTPException(status_code=404, detail="campanha sem imagem")
    return Response(content=campanha.imagem_dados, media_type=campanha.imagem_mime, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/campanhas/{campanha_id}/imagens", dependencies=campaign_operator_only, tags=["campanhas"])
def campaign_images(campanha_id: uuid.UUID, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> dict[str, int]:
    campanha = _campaign_for_context(session, campanha_id, context)
    if not campanha.imagem_dados:
        raise HTTPException(status_code=404, detail="campanha sem imagem")
    extra = session.scalar(select(func.count(CampanhaImagem.id)).where(CampanhaImagem.campanha_id == campanha_id)) or 0
    return {"total": 1 + extra}


@router.get("/campanhas/{campanha_id}/imagens/{posicao}", dependencies=campaign_operator_only, tags=["campanhas"])
def campaign_image_at(campanha_id: uuid.UUID, posicao: int, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> Response:
    campanha = _campaign_for_context(session, campanha_id, context)
    if posicao == 0 and campanha.imagem_dados and campanha.imagem_mime:
        return Response(content=campanha.imagem_dados, media_type=campanha.imagem_mime, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
    photo = session.scalar(select(CampanhaImagem).where(CampanhaImagem.campanha_id == campanha_id, CampanhaImagem.posicao == posicao))
    if photo is None:
        raise HTTPException(status_code=404, detail="imagem não encontrada")
    return Response(content=photo.dados, media_type=photo.mime, headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/campanhas", response_model=list[CampanhaListRead], dependencies=campaign_operator_only, tags=["campanhas"])
def list_campanhas(context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> list[dict[str, object]]:
    item_count = select(func.count(CampanhaItem.id)).where(CampanhaItem.campanha_id == Campanha.id).scalar_subquery()
    recipient_count = select(func.count(CampanhaDestinatario.id)).where(CampanhaDestinatario.campanha_id == Campanha.id).scalar_subquery()
    simulated_count = select(func.count(CampanhaDestinatario.id)).where(CampanhaDestinatario.campanha_id == Campanha.id, CampanhaDestinatario.status_simulacao == "SIMULADA").scalar_subquery()
    scheduled_count = select(func.count(CampanhaAgendamentoDestinatario.id)).where(
        CampanhaAgendamentoDestinatario.campanha_id == Campanha.id,
    ).scalar_subquery()
    processed_count = select(func.count(CampanhaAgendamentoDestinatario.id)).where(
        CampanhaAgendamentoDestinatario.campanha_id == Campanha.id,
        CampanhaAgendamentoDestinatario.status.in_(("SOLICITADO", "IGNORADO", "FALHA", "INCERTO", "CANCELADO")),
    ).scalar_subquery()
    scheduled_status = select(CampanhaAgendamento.status).where(
        CampanhaAgendamento.campanha_1_id == Campanha.id,
    ).order_by(CampanhaAgendamento.created_at.desc()).limit(1).scalar_subquery()
    query = select(
        Campanha, item_count, recipient_count, simulated_count,
        scheduled_count, processed_count, scheduled_status,
    ).where(Campanha.excluida_em.is_(None)).order_by(Campanha.created_at.desc())
    if context.role == "VENDEDOR":
        if context.user_id is None:
            return []
        query = query.where(Campanha.responsavel_id == uuid.UUID(context.user_id))
    campaigns = session.execute(query).all()
    result = []
    for campanha, itens_count, destinatarios_count, simulados, agendados, processados, fila_status in campaigns:
        automatic = campanha.envio_automatico
        display_status = (
            CampaignStatus.AGENDADA.value if fila_status == "ATIVO"
            else CampaignStatus.ENCERRADA.value if fila_status in {"PARADO", "CONCLUIDO"}
            else campanha.status
        ) if automatic else campanha.status
        block_reason = campaign_block_reason(campanha)
        if block_reason == "Campanha expirada":
            display_status = "EXPIRADA"
        elif block_reason == "Campanha ainda não iniciou":
            display_status = "AGUARDANDO_INICIO"
        result.append({"id": campanha.id, "nome": campanha.nome, "descricao": campanha.descricao, "mensagem": campanha.mensagem, "inicio_em": campanha.inicio_em, "fim_em": campanha.fim_em, "imagem_mime": campanha.imagem_mime, "envio_automatico": automatic, "status": display_status, "ativa": campanha.ativa, "created_at": campanha.created_at, "updated_at": campanha.updated_at, "itens_count": itens_count, "destinatarios_count": agendados if automatic else destinatarios_count, "destinatarios_simulados": simulados, "destinatarios_processados": processados if automatic else None})
    return result


@router.get("/campanhas/{campanha_id}/destinatarios", dependencies=campaign_operator_only, tags=["campanhas"])
def list_destinatarios(campanha_id: uuid.UUID, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> list[dict[str, str | None]]:
    _campaign_for_context(session, campanha_id, context)
    destinatarios = session.scalars(select(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id == campanha_id)).all()
    return [{"id": str(item.id), "cliente_id": str(item.cliente_id), "status_simulacao": item.status_simulacao, "simulacao_realizada_em": item.simulacao_realizada_em.isoformat() if item.simulacao_realizada_em else None} for item in destinatarios]


@router.get("/conversas/{conversa_id}/contexto-comercial", response_model=ContextoComercialRead, tags=["conversas"])
def conversation_commercial_context(conversa_id: uuid.UUID, context: SessionContext = Depends(require_session), session: Session = Depends(get_session)) -> dict[str, object | list[dict[str, object]] | None]:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    _ensure_conversation_access(conversa, context)
    message = session.scalar(select(Mensagem).where(Mensagem.conversa_id == conversa_id, Mensagem.campanha_id.is_not(None)).order_by(desc(Mensagem.created_at)).limit(1))
    if message is None or message.campanha_id is None:
        return {"campanha": None, "produtos": []}
    campanha = session.get(Campanha, message.campanha_id)
    if campanha is None:
        return {"campanha": None, "produtos": []}
    itens = session.scalars(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha.id).order_by(CampanhaItem.created_at)).all()
    return {"campanha": ContextoCampanhaRead(id=campanha.id, nome=campanha.nome, status=campanha.status, created_at=campanha.created_at), "produtos": [ContextoProdutoRead(codigo=item.codigo_snapshot, descricao=item.descricao_snapshot, unidade=item.unidade_snapshot, preco_referencia=item.preco_referencia_snapshot, preco_promocional=item.preco_promocional_snapshot, texto_oferta=item.texto_snapshot, validade_inicio=item.validade_inicio_snapshot, validade_fim=item.validade_fim_snapshot) for item in itens]}


@router.get("/campanhas/{campanha_id}/detalhes", response_model=CampanhaDetalhesRead, dependencies=campaign_operator_only, tags=["campanhas"])
def campaign_details(campanha_id: uuid.UUID, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> CampanhaDetalhesRead:
    campanha = _campaign_for_context(session, campanha_id, context)
    itens = session.scalars(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id).order_by(CampanhaItem.created_at)).all()
    destinatarios = session.scalars(select(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id == campanha_id)).all()
    outbound = session.execute(
        select(Conversa.cliente_id, Mensagem.status_envio)
        .join(Mensagem, Mensagem.conversa_id == Conversa.id)
        .where(
            Mensagem.campanha_id == campanha_id,
            or_(Mensagem.origem_id.startswith("primeiro:"), Mensagem.origem_id.startswith("reenvio:")),
        )
        .order_by(Mensagem.created_at, Mensagem.id)
    )
    delivery_by_client = {client_id: delivery_status for client_id, delivery_status in outbound}
    return CampanhaDetalhesRead(
        campanha=CampanhaRead.model_validate(campanha).model_copy(update={
            "status": "EXPIRADA" if campaign_block_reason(campanha) == "Campanha expirada" else campanha.status,
        }),
        itens=[CampanhaItemRead.model_validate(item) for item in itens],
        destinatarios=[
            CampanhaDestinatarioRead.model_validate(item).model_copy(
                update={"status_envio": delivery_by_client.get(item.cliente_id)}
            )
            for item in destinatarios
        ],
    )


@router.post("/campanhas/preview", response_model=CampanhaPreviewRead, dependencies=campaign_operator_only, tags=["campanhas"])
def preview_campanha(payload: CampanhaPreviewCreate, session: Session = Depends(get_session)) -> dict[str, str]:
    items: list[CampaignCompositionItem] = []
    for selected in payload.itens:
        produto = session.get(Produto, selected.produto_id)
        oferta = session.get(Oferta, selected.oferta_id) if selected.oferta_id else None
        if produto is None:
            raise HTTPException(status_code=404, detail="produto não encontrado")
        has_stock = session.scalar(select(ProdutoEstoque.id).where(
            ProdutoEstoque.produto_id == produto.id,
            ProdutoEstoque.quantidade_disponivel > 0,
        ).limit(1))
        if not produto.ativo or has_stock is None:
            raise HTTPException(status_code=422, detail="somente produtos ativos com estoque podem entrar na campanha")
        if oferta and oferta.produto_id != produto.id:
            raise HTTPException(status_code=422, detail="oferta não pertence ao produto")
        if produto.preco_referencia is None and oferta is None:
            raise HTTPException(status_code=422, detail=f"produto {produto.codigo} precisa de uma oferta")
        items.append(CampaignCompositionItem(codigo=produto.codigo, descricao=produto.descricao, unidade=produto.unidade_embalagem, preco_referencia=produto.preco_referencia, preco_promocional=oferta.preco_promocional if oferta else None, texto=oferta.descricao_comercial if oferta else produto.descricao, validade_inicio=oferta.validade_inicio if oferta else None, validade_fim=oferta.validade_fim if oferta else None))
    return {"mensagem": compose_campaign_message(payload.mensagem_abertura, items)}


@router.get("/status", dependencies=admin_only, tags=["operacional"])
async def system_status() -> dict[str, str | bool]:
    import httpx

    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            response = await client.get(f"{settings.ollama_endpoint}/api/tags")
            response.raise_for_status()
        return {"ollama": "ativo", "homologacao": settings.homologation_enabled, "modelo": settings.ollama_model}
    except httpx.HTTPError:
        return {"ollama": "indisponivel", "homologacao": settings.homologation_enabled, "modelo": settings.ollama_model}


@router.post("/campanhas/{campanha_id}/itens", response_model=CampanhaItemRead, status_code=status.HTTP_201_CREATED, dependencies=campaign_operator_only, tags=["campanhas"])
def add_campanha_item(campanha_id: uuid.UUID, payload: CampanhaItemCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> CampanhaItem:
    campanha = _campaign_for_context(session, campanha_id, context)
    if campanha.excluida_em is not None:
        raise HTTPException(status_code=409, detail="campanha arquivada")
    if campanha.envio_automatico:
        raise HTTPException(status_code=409, detail="campanha automática não aceita itens manuais")
    produto = session.get(Produto, payload.produto_id)
    oferta = session.get(Oferta, payload.oferta_id) if payload.oferta_id else None
    if campanha is None or produto is None:
        raise HTTPException(status_code=404, detail="campanha ou produto não encontrado")
    has_stock = session.scalar(select(ProdutoEstoque.id).where(
        ProdutoEstoque.produto_id == produto.id,
        ProdutoEstoque.quantidade_disponivel > 0,
    ).limit(1))
    if not produto.ativo or has_stock is None:
        raise HTTPException(status_code=422, detail="somente produtos ativos com estoque podem entrar na campanha")
    if oferta and oferta.produto_id != produto.id:
        raise HTTPException(status_code=422, detail="oferta não pertence ao produto")
    if produto.preco_referencia is None and oferta is None:
        raise HTTPException(status_code=422, detail="produto sem preço de referência precisa de uma oferta")
    existing = session.scalar(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id, CampanhaItem.produto_id == produto.id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="produto já selecionado nesta campanha")
    item = CampanhaItem(campanha_id=campanha_id, produto_id=produto.id, oferta_id=oferta.id if oferta else None, codigo_snapshot=produto.codigo, descricao_snapshot=produto.descricao, unidade_snapshot=produto.unidade_embalagem, preco_referencia_snapshot=produto.preco_referencia, preco_promocional_snapshot=oferta.preco_promocional if oferta else None, texto_snapshot=oferta.descricao_comercial if oferta else produto.descricao, validade_inicio_snapshot=oferta.validade_inicio if oferta else None, validade_fim_snapshot=oferta.validade_fim if oferta else None)
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.post("/campanhas/{campanha_id}/compor", response_model=CampanhaRead, dependencies=campaign_operator_only, tags=["campanhas"])
def compose_campanha(campanha_id: uuid.UUID, payload: CampanhaComporCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> Campanha:
    campanha = _campaign_for_context(session, campanha_id, context)
    if campanha.excluida_em is not None:
        raise HTTPException(status_code=409, detail="campanha arquivada")
    if campanha.imagem_dados:
        return campanha
    itens = session.scalars(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id).order_by(CampanhaItem.created_at)).all()
    if not itens:
        raise HTTPException(status_code=422, detail="campanha precisa de ao menos um item promocional")
    if "Confira os itens selecionados:" not in campanha.mensagem:
        campanha.mensagem = compose_campaign_message(payload.mensagem_abertura, (snapshot_item(item) for item in itens))
        session.commit()
    session.refresh(campanha)
    return campanha


@router.post("/campanhas/{campanha_id}/destinatarios", status_code=status.HTTP_201_CREATED, dependencies=campaign_operator_only, tags=["campanhas"])
def add_destinatario(campanha_id: uuid.UUID, payload: CampanhaDestinatarioCreate, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> dict[str, str]:
    campanha = _campaign_for_context(session, campanha_id, context)
    if campanha.excluida_em is not None:
        raise HTTPException(status_code=409, detail="campanha arquivada")
    if campanha.envio_automatico:
        raise HTTPException(status_code=409, detail="destinatários da campanha automática são definidos pela fila")
    cliente = session.get(Cliente, payload.cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    if context.role == "VENDEDOR" and not cliente.autorizado_mensagens_teste:
        raise HTTPException(status_code=422, detail="destinatário sem autorização explícita para homologação")
    reason = campaign_simulation_block_reason(session, cliente)
    if reason:
        raise HTTPException(status_code=422, detail=reason)
    destinatario = CampanhaDestinatario(campanha_id=campanha_id, cliente_id=payload.cliente_id, permitido_envio_teste=True)
    session.add(destinatario)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="destinatário já selecionado") from exc
    return {"status": "selecionado", "destinatario_id": str(destinatario.id)}


class CampaignDispatchRequest(BaseModel):
    confirmar: bool


@router.post("/campanhas/{campanha_id}/enviar", dependencies=campaign_operator_only, tags=["campanhas"])
async def send_campaign(
    campanha_id: uuid.UUID,
    payload: CampaignDispatchRequest,
    context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    if not payload.confirmar:
        raise HTTPException(status_code=422, detail="confirmação explícita obrigatória")
    try:
        return await dispatch_campaign(session, get_settings(), context, campanha_id)
    except ChannelError as exc:
        session.rollback()
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@router.post("/campanhas/{campanha_id}/simular", dependencies=campaign_operator_only, tags=["campanhas"])
def simulate_campaign(campanha_id: uuid.UUID, context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")), session: Session = Depends(get_session)) -> dict[str, int | str]:
    if not get_settings().homologation_enabled:
        raise HTTPException(status_code=503, detail="homologação desabilitada")
    campanha = _campaign_for_context(session, campanha_id, context)
    block_reason = campaign_block_reason(campanha)
    if block_reason:
        raise HTTPException(status_code=409, detail=block_reason)
    if campanha.envio_automatico:
        raise HTTPException(status_code=409, detail="campanha automática é simulada pela fila")
    if campanha.status == CampaignStatus.SIMULADA.value:
        return {"status": campanha.status, "destinatarios_simulados": 0}
    if not campanha.imagem_dados and not session.scalar(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id)):
        raise HTTPException(status_code=422, detail="campanha precisa de ao menos um item promocional")
    itens = session.scalars(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id).order_by(CampanhaItem.created_at)).all()
    if not campanha.imagem_dados and "Confira os itens selecionados:" not in campanha.mensagem:
        campanha.mensagem = compose_campaign_message(campanha.mensagem, (snapshot_item(item) for item in itens))
    destinatarios = list(session.scalars(select(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id == campanha_id, CampanhaDestinatario.permitido_envio_teste.is_(True))))
    count = 0
    ignored_count = 0
    ignored_reasons: set[str] = set()
    for destinatario in destinatarios:
        cliente = session.get(Cliente, destinatario.cliente_id)
        if not cliente:
            ignored_count += 1
            ignored_reasons.add("Cadastro de cliente não encontrado.")
            continue
        reason = campaign_simulation_block_reason(session, cliente)
        if reason:
            ignored_count += 1
            ignored_reasons.add(reason)
            continue
        origem_id = f"simulacao:{campanha_id}:{cliente.id}"
        if session.scalar(select(Mensagem).where(Mensagem.origem_id == origem_id)):
            continue
        session.add(Mensagem(conversa_id=_ensure_conversation(session, cliente.id), origem_id=origem_id, direcao="SAIDA", conteudo=campanha.mensagem, modo="SIMULADA", status_envio="NAO_ENVIADA", campanha_id=campanha_id))
        destinatario.status_simulacao = "SIMULADA"
        destinatario.simulacao_realizada_em = datetime.now(UTC)
        count += 1
    if not count:
        if ignored_reasons:
            reason = min(ignored_reasons)
            raise HTTPException(
                status_code=422,
                detail=f"Nenhum destinatário elegível para simulação. {reason}",
            )
        raise HTTPException(status_code=422, detail="campanha precisa de ao menos um destinatário autorizado")
    campanha.status = CampaignStatus.SIMULADA.value
    session.commit()
    return {
        "status": "SIMULADA",
        "destinatarios_simulados": count,
        "destinatarios_ignorados": ignored_count,
    }


def _ensure_conversation(session: Session, cliente_id: uuid.UUID) -> uuid.UUID:
    existing = session.scalar(select(Conversa).where(Conversa.cliente_id == cliente_id, Conversa.estado != "FINALIZADO"))
    if existing:
        return existing.id
    conversa = Conversa(cliente_id=cliente_id, estado="PROMOCAO_ENVIADA")
    session.add(conversa)
    session.flush()
    return conversa.id

