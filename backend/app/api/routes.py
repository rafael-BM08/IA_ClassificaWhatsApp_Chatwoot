import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..api.security import (
    authenticate_admin,
    create_session,
    require_session,
    revoke_session,
    set_session_cookies,
)
from ..config import get_settings
from ..core.enums import CampaignStatus, ConversationState, InterestCategory
from ..core.state_machine import apply_classification, transition
from ..db.session import get_session
from ..integrations.ai.ollama import OllamaClassifier
from ..models import (
    Atendimento,
    Campanha,
    CampanhaDestinatario,
    CampanhaItem,
    ClassificacaoIA,
    Cliente,
    Conversa,
    HistoricoEvento,
    Mensagem,
    Oferta,
    Produto,
)
from ..schemas.catalog import (
    CampanhaCreate,
    CampanhaDestinatarioCreate,
    CampanhaItemCreate,
    CampanhaItemRead,
    CampanhaRead,
    OfertaCreate,
    OfertaRead,
    OfertaUpdate,
    ProdutoCreate,
    ProdutoRead,
    ProdutoUpdate,
)
from ..schemas.conversations import (
    AdminLogin,
    ClassificacaoRead,
    ClassificacaoRequest,
    ClienteCreate,
    ClienteRead,
    ClienteUpdate,
    ConversaCreate,
    ConversaListRead,
    ConversaRead,
    MensagemCreate,
    MensagemRead,
)

auth_router = APIRouter(tags=["autenticacao"])
router = APIRouter(dependencies=[Depends(require_session)])


@auth_router.post("/login")
def login(payload: AdminLogin, response: Response) -> dict[str, str]:
    authenticate_admin(payload.token)
    session_id, csrf_token = create_session()
    set_session_cookies(response, session_id, csrf_token)
    return {"status": "autenticado"}


@auth_router.post("/logout", dependencies=[Depends(require_session)])
def logout(response: Response, session_id: str | None = Cookie(default=None, alias="ccav_session")) -> dict[str, str]:
    revoke_session(session_id)
    response.delete_cookie("ccav_session", path="/")
    response.delete_cookie("ccav_csrf", path="/")
    return {"status": "encerrado"}


@auth_router.get("/me", dependencies=[Depends(require_session)])
def current_session() -> dict[str, str]:
    return {"status": "autenticado"}


@router.post("/clientes", response_model=ClienteRead, status_code=status.HTTP_201_CREATED, tags=["clientes"])
def create_cliente(payload: ClienteCreate, session: Session = Depends(get_session)) -> Cliente:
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
    return cliente


@router.get("/clientes", response_model=list[ClienteRead], tags=["clientes"])
def list_clientes(session: Session = Depends(get_session)) -> list[Cliente]:
    return list(session.scalars(select(Cliente).order_by(Cliente.nome)))


@router.patch("/clientes/{cliente_id}", response_model=ClienteRead, tags=["clientes"])
def update_cliente(cliente_id: uuid.UUID, payload: ClienteUpdate, session: Session = Depends(get_session)) -> Cliente:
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
    return cliente


@router.patch("/clientes/{cliente_id}/desativar", response_model=ClienteRead, tags=["clientes"])
def deactivate_cliente(cliente_id: uuid.UUID, session: Session = Depends(get_session)) -> Cliente:
    cliente = session.get(Cliente, cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    cliente.ativo = False
    session.commit()
    session.refresh(cliente)
    return cliente


@router.post("/conversas", response_model=ConversaRead, status_code=status.HTTP_201_CREATED, tags=["conversas"])
def create_conversa(payload: ConversaCreate, session: Session = Depends(get_session)) -> Conversa:
    if session.get(Cliente, payload.cliente_id) is None:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    conversa = Conversa(cliente_id=payload.cliente_id, estado=payload.estado.value)
    session.add(conversa)
    session.commit()
    session.refresh(conversa)
    return conversa


@router.get("/conversas", response_model=list[ConversaListRead], tags=["conversas"])
def list_conversas(estado: ConversationState | None = None, session: Session = Depends(get_session)) -> list[dict[str, object]]:
    query = select(Conversa).order_by(Conversa.updated_at.desc())
    if estado is not None:
        query = query.where(Conversa.estado == estado.value)
    result = []
    for conversa in session.scalars(query):
        cliente = session.get(Cliente, conversa.cliente_id)
        last_message = session.scalar(select(Mensagem).where(Mensagem.conversa_id == conversa.id).order_by(desc(Mensagem.created_at)).limit(1))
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
        })
    return result


@router.get("/conversas/{conversa_id}", response_model=ConversaRead, tags=["conversas"])
def read_conversa(conversa_id: uuid.UUID, session: Session = Depends(get_session)) -> Conversa:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    return conversa


@router.post("/conversas/{conversa_id}/mensagens", response_model=MensagemRead, status_code=status.HTTP_201_CREATED, tags=["mensagens"])
def create_mensagem(conversa_id: uuid.UUID, payload: MensagemCreate, session: Session = Depends(get_session)) -> Mensagem:
    if session.get(Conversa, conversa_id) is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    existing = session.scalar(select(Mensagem).where(Mensagem.origem_id == payload.origem_id))
    if existing is not None:
        return existing
    mensagem = Mensagem(conversa_id=conversa_id, **payload.model_dump())
    session.add(mensagem)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        existing = session.scalar(select(Mensagem).where(Mensagem.origem_id == payload.origem_id))
        if existing is not None:
            return existing
        raise HTTPException(status_code=409, detail="mensagem duplicada") from exc
    session.refresh(mensagem)
    return mensagem


@router.post("/conversas/{conversa_id}/classificar", response_model=ClassificacaoRead, tags=["ia"])
async def classify_message(conversa_id: uuid.UUID, payload: ClassificacaoRequest, session: Session = Depends(get_session)) -> ClassificacaoIA:
    conversa = session.get(Conversa, conversa_id)
    mensagem = session.get(Mensagem, payload.mensagem_id)
    if conversa is None or mensagem is None or mensagem.conversa_id != conversa_id:
        raise HTTPException(status_code=404, detail="conversa ou mensagem não encontrada")
    if conversa.estado in {ConversationState.ATENDIMENTO_HUMANO.value, ConversationState.FINALIZADO.value, ConversationState.NAO_CONTATAR.value}:
        raise HTTPException(status_code=409, detail="conversa não disponível para automação")
    settings = get_settings()
    result = await OllamaClassifier(settings.ollama_endpoint, settings.ollama_model, settings.ollama_timeout).classify(mensagem.conteudo)
    classificacao = ClassificacaoIA(conversa_id=conversa_id, mensagem_id=mensagem.id, categoria=result.category.value, resposta_bruta=result.raw_response, requer_revisao=result.needs_human_review)
    session.add(classificacao)
    if result.category == InterestCategory.NAO_CONTATAR:
        cliente = session.get(Cliente, conversa.cliente_id)
        if cliente:
            cliente.bloqueado = True
    try:
        conversa.estado = apply_classification(ConversationState(conversa.estado), result.category)
    except ValueError:
        classificacao.requer_revisao = True
    session.add(HistoricoEvento(conversa_id=conversa_id, evento="CLASSIFICACAO_IA", origem="IA", detalhes=result.category.value))
    session.commit()
    session.refresh(classificacao)
    return classificacao


@router.get("/conversas/{conversa_id}/mensagens", response_model=list[MensagemRead], tags=["mensagens"])
def list_mensagens(conversa_id: uuid.UUID, session: Session = Depends(get_session)) -> list[Mensagem]:
    if session.get(Conversa, conversa_id) is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    return list(session.scalars(select(Mensagem).where(Mensagem.conversa_id == conversa_id).order_by(Mensagem.created_at)))


@router.get("/conversas/{conversa_id}/classificacoes", response_model=list[ClassificacaoRead], tags=["ia"])
def list_classificacoes(conversa_id: uuid.UUID, session: Session = Depends(get_session)) -> list[ClassificacaoIA]:
    if session.get(Conversa, conversa_id) is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    return list(session.scalars(select(ClassificacaoIA).where(ClassificacaoIA.conversa_id == conversa_id).order_by(ClassificacaoIA.created_at.desc())))


@router.post("/conversas/{conversa_id}/assumir", response_model=ConversaRead, tags=["atendimentos"])
def assume_conversa(conversa_id: uuid.UUID, session: Session = Depends(get_session)) -> Conversa:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    current = ConversationState(conversa.estado)
    if current == ConversationState.INTERESSE_DETECTADO:
        current = transition(current, ConversationState.AGUARDANDO_HUMANO)
    try:
        conversa.estado = transition(current, ConversationState.ATENDIMENTO_HUMANO).value
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="conversa não está aguardando atendimento humano") from exc
    session.add(Atendimento(conversa_id=conversa_id, assumido_em=datetime.now(UTC)))
    session.add(HistoricoEvento(conversa_id=conversa_id, evento="TRANSFERENCIA_HUMANO", origem="USUARIO"))
    session.commit()
    session.refresh(conversa)
    return conversa


@router.post("/conversas/{conversa_id}/finalizar", response_model=ConversaRead, tags=["atendimentos"])
def finalize_conversa(conversa_id: uuid.UUID, session: Session = Depends(get_session)) -> Conversa:
    conversa = session.get(Conversa, conversa_id)
    if conversa is None:
        raise HTTPException(status_code=404, detail="conversa não encontrada")
    try:
        conversa.estado = transition(ConversationState(conversa.estado), ConversationState.FINALIZADO).value
    except ValueError as exc:
        raise HTTPException(status_code=409, detail="conversa não está em atendimento humano") from exc
    session.add(HistoricoEvento(conversa_id=conversa_id, evento="ATENDIMENTO_FINALIZADO", origem="USUARIO"))
    session.commit()
    return conversa


@router.post("/produtos", response_model=ProdutoRead, status_code=status.HTTP_201_CREATED, tags=["produtos"])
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


@router.get("/produtos", response_model=list[ProdutoRead], tags=["produtos"])
def list_produtos(session: Session = Depends(get_session)) -> list[Produto]:
    return list(session.scalars(select(Produto).order_by(Produto.codigo)))


@router.patch("/produtos/{produto_id}/desativar", response_model=ProdutoRead, tags=["produtos"])
def deactivate_produto(produto_id: uuid.UUID, session: Session = Depends(get_session)) -> Produto:
    produto = session.get(Produto, produto_id)
    if produto is None:
        raise HTTPException(status_code=404, detail="produto não encontrado")
    produto.ativo = False
    session.commit()
    session.refresh(produto)
    return produto


@router.patch("/produtos/{produto_id}", response_model=ProdutoRead, tags=["produtos"])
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


@router.post("/ofertas", response_model=OfertaRead, status_code=status.HTTP_201_CREATED, tags=["ofertas"])
def create_oferta(payload: OfertaCreate, session: Session = Depends(get_session)) -> Oferta:
    if session.get(Produto, payload.produto_id) is None:
        raise HTTPException(status_code=404, detail="produto não encontrado")
    if payload.validade_fim and payload.validade_inicio and payload.validade_fim < payload.validade_inicio:
        raise HTTPException(status_code=422, detail="validade final anterior à inicial")
    oferta = Oferta(**payload.model_dump())
    session.add(oferta)
    session.commit()
    session.refresh(oferta)
    return oferta


@router.get("/ofertas", response_model=list[OfertaRead], tags=["ofertas"])
def list_ofertas(produto_id: uuid.UUID | None = None, session: Session = Depends(get_session)) -> list[Oferta]:
    query = select(Oferta).order_by(Oferta.created_at.desc())
    if produto_id is not None:
        query = query.where(Oferta.produto_id == produto_id)
    return list(session.scalars(query))


@router.patch("/ofertas/{oferta_id}", response_model=OfertaRead, tags=["ofertas"])
def update_oferta(oferta_id: uuid.UUID, payload: OfertaUpdate, session: Session = Depends(get_session)) -> Oferta:
    oferta = session.get(Oferta, oferta_id)
    if oferta is None:
        raise HTTPException(status_code=404, detail="oferta não encontrada")
    if payload.validade_fim and payload.validade_inicio and payload.validade_fim < payload.validade_inicio:
        raise HTTPException(status_code=422, detail="validade final anterior à inicial")
    for key, value in payload.model_dump().items():
        setattr(oferta, key, value)
    session.commit()
    session.refresh(oferta)
    return oferta


@router.post("/campanhas", response_model=CampanhaRead, status_code=status.HTTP_201_CREATED, tags=["campanhas"])
def create_campanha(payload: CampanhaCreate, session: Session = Depends(get_session)) -> Campanha:
    campanha = Campanha(**payload.model_dump())
    session.add(campanha)
    session.commit()
    session.refresh(campanha)
    return campanha


@router.get("/campanhas", response_model=list[CampanhaRead], tags=["campanhas"])
def list_campanhas(session: Session = Depends(get_session)) -> list[Campanha]:
    return list(session.scalars(select(Campanha).order_by(Campanha.created_at.desc())))


@router.get("/campanhas/{campanha_id}/destinatarios", tags=["campanhas"])
def list_destinatarios(campanha_id: uuid.UUID, session: Session = Depends(get_session)) -> list[dict[str, str | None]]:
    if session.get(Campanha, campanha_id) is None:
        raise HTTPException(status_code=404, detail="campanha não encontrada")
    destinatarios = session.scalars(select(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id == campanha_id)).all()
    return [{"id": str(item.id), "cliente_id": str(item.cliente_id), "status_simulacao": item.status_simulacao, "simulacao_realizada_em": item.simulacao_realizada_em.isoformat() if item.simulacao_realizada_em else None} for item in destinatarios]


@router.get("/campanhas/{campanha_id}/detalhes", tags=["campanhas"])
def campaign_details(campanha_id: uuid.UUID, session: Session = Depends(get_session)) -> dict[str, object]:
    campanha = session.get(Campanha, campanha_id)
    if campanha is None:
        raise HTTPException(status_code=404, detail="campanha não encontrada")
    itens = session.scalars(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id).order_by(CampanhaItem.created_at)).all()
    destinatarios = session.scalars(select(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id == campanha_id)).all()
    return {
        "campanha": campanha,
        "itens": itens,
        "destinatarios": [{"id": item.id, "cliente_id": item.cliente_id, "status_simulacao": item.status_simulacao, "simulacao_realizada_em": item.simulacao_realizada_em} for item in destinatarios],
    }


@router.get("/status", tags=["operacional"])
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


@router.post("/campanhas/{campanha_id}/itens", response_model=CampanhaItemRead, status_code=status.HTTP_201_CREATED, tags=["campanhas"])
def add_campanha_item(campanha_id: uuid.UUID, payload: CampanhaItemCreate, session: Session = Depends(get_session)) -> CampanhaItem:
    campanha = session.get(Campanha, campanha_id)
    produto = session.get(Produto, payload.produto_id)
    oferta = session.get(Oferta, payload.oferta_id) if payload.oferta_id else None
    if campanha is None or produto is None:
        raise HTTPException(status_code=404, detail="campanha ou produto não encontrado")
    if oferta and oferta.produto_id != produto.id:
        raise HTTPException(status_code=422, detail="oferta não pertence ao produto")
    existing = session.scalar(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id, CampanhaItem.produto_id == produto.id))
    if existing is not None:
        raise HTTPException(status_code=409, detail="produto já selecionado nesta campanha")
    item = CampanhaItem(campanha_id=campanha_id, produto_id=produto.id, oferta_id=oferta.id if oferta else None, codigo_snapshot=produto.codigo, descricao_snapshot=produto.descricao, unidade_snapshot=produto.unidade_embalagem, preco_referencia_snapshot=produto.preco_referencia, preco_promocional_snapshot=oferta.preco_promocional if oferta else None, texto_snapshot=oferta.descricao_comercial if oferta else produto.descricao, validade_inicio_snapshot=oferta.validade_inicio if oferta else None, validade_fim_snapshot=oferta.validade_fim if oferta else None)
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


@router.post("/campanhas/{campanha_id}/destinatarios", status_code=status.HTTP_201_CREATED, tags=["campanhas"])
def add_destinatario(campanha_id: uuid.UUID, payload: CampanhaDestinatarioCreate, session: Session = Depends(get_session)) -> dict[str, str]:
    if session.get(Campanha, campanha_id) is None:
        raise HTTPException(status_code=404, detail="campanha não encontrada")
    cliente = session.get(Cliente, payload.cliente_id)
    if cliente is None:
        raise HTTPException(status_code=404, detail="cliente não encontrado")
    permitido = cliente.homologacao and cliente.ativo and cliente.autorizado_mensagens_teste and not cliente.bloqueado
    if not permitido:
        raise HTTPException(status_code=422, detail="cliente não autorizado para simulação")
    destinatario = CampanhaDestinatario(campanha_id=campanha_id, cliente_id=payload.cliente_id, permitido_envio_teste=True)
    session.add(destinatario)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(status_code=409, detail="destinatário já selecionado") from exc
    return {"status": "selecionado", "destinatario_id": str(destinatario.id)}


@router.post("/campanhas/{campanha_id}/simular", tags=["campanhas"])
def simulate_campaign(campanha_id: uuid.UUID, session: Session = Depends(get_session)) -> dict[str, int | str]:
    if not get_settings().homologation_enabled:
        raise HTTPException(status_code=503, detail="homologação desabilitada")
    campanha = session.get(Campanha, campanha_id)
    if campanha is None:
        raise HTTPException(status_code=404, detail="campanha não encontrada")
    if campanha.status == CampaignStatus.SIMULADA.value:
        return {"status": campanha.status, "destinatarios_simulados": 0}
    if not session.scalar(select(CampanhaItem).where(CampanhaItem.campanha_id == campanha_id)):
        raise HTTPException(status_code=422, detail="campanha precisa de ao menos um item promocional")
    destinatarios = list(session.scalars(select(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id == campanha_id, CampanhaDestinatario.permitido_envio_teste.is_(True))))
    count = 0
    for destinatario in destinatarios:
        cliente = session.get(Cliente, destinatario.cliente_id)
        if not cliente or not cliente.homologacao or not cliente.autorizado_mensagens_teste or cliente.bloqueado:
            continue
        origem_id = f"simulacao:{campanha_id}:{cliente.id}"
        if session.scalar(select(Mensagem).where(Mensagem.origem_id == origem_id)):
            continue
        session.add(Mensagem(conversa_id=_ensure_conversation(session, cliente.id), origem_id=origem_id, direcao="SAIDA", conteudo=campanha.mensagem, modo="SIMULADA", status_envio="NAO_ENVIADA", campanha_id=campanha_id))
        destinatario.status_simulacao = "SIMULADA"
        destinatario.simulacao_realizada_em = datetime.now(UTC)
        count += 1
    if not count and not destinatarios:
        raise HTTPException(status_code=422, detail="campanha precisa de ao menos um destinatário autorizado")
    campanha.status = CampaignStatus.SIMULADA.value
    session.commit()
    return {"status": "SIMULADA", "destinatarios_simulados": count}


def _ensure_conversation(session: Session, cliente_id: uuid.UUID) -> uuid.UUID:
    existing = session.scalar(select(Conversa).where(Conversa.cliente_id == cliente_id, Conversa.estado != "FINALIZADO"))
    if existing:
        return existing.id
    conversa = Conversa(cliente_id=cliente_id, estado="PROMOCAO_ENVIADA")
    session.add(conversa)
    session.flush()
    return conversa.id

