import type { FormEvent } from "react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Badge, Card, EmptyState, Modal } from "../../components/ui";
import { api } from "../../services/api";
import type { Classificacao, ContextoComercial, Conversa, ConversationState, Mensagem, UserRole } from "../../types/api";
import { ConversationDetails } from "./components/ConversationDetails";
import { ConversationList, stateLabels } from "./components/ConversationList";
import { MessageBubble } from "./components/MessageBubble";
import { PromotionalPendingQueue } from "./components/PromotionalPendingQueue";
import { ReviewQueue } from "./components/ReviewQueue";
import { WhatsAppReply } from "./components/WhatsAppReply";
import { visibleConversationMessages } from "./conversationMessages";

type Filter = "TODAS" | "AGUARDANDO_HUMANO" | "INTERESSE_DETECTADO" | "ATENDIMENTO_HUMANO" | "FINALIZADAS";
const adminFilters: { key: Filter; label: string }[] = [
  { key: "TODAS", label: "Todas" }, { key: "AGUARDANDO_HUMANO", label: "Aguardando humano" },
  { key: "INTERESSE_DETECTADO", label: "Interesse detectado" }, { key: "ATENDIMENTO_HUMANO", label: "Em atendimento" },
  { key: "FINALIZADAS", label: "Finalizadas" },
];
const sellerFilters = adminFilters.slice(0, 4);

function normalize(value: string) {
  const digits = value.replace(/\D/g, "");
  return digits ? digits : value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase();
}
function initials(value: string) { return value.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase(); }
function phone(value: string) { return value.startsWith("+55") ? `(${value.slice(3, 5)}) ${value.slice(5, 10)}-${value.slice(10)}` : value; }

function AtendimentosCore({ onError, role, userId }: { onError: (message: string) => void; role: UserRole; userId?: string | null }) {
  const [items, setItems] = useState<Conversa[]>([]);
  const [selected, setSelected] = useState<Conversa>();
  const [messages, setMessages] = useState<Mensagem[]>([]);
  const [classifications, setClassifications] = useState<Classificacao[]>([]);
  const [commercialContext, setCommercialContext] = useState<ContextoComercial>();
  const [reply, setReply] = useState("");
  const [filter, setFilter] = useState<Filter>("TODAS");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [showFinalizeModal, setShowFinalizeModal] = useState(false);
  const [archived, setArchived] = useState(false);
  const [firstContactTestEnabled, setFirstContactTestEnabled] = useState(false);
  const [firstContactBlockReason, setFirstContactBlockReason] = useState("Consulte Configurações para ver o que falta habilitar.");

  const load = useCallback(async () => {
    try {
      const conversations = archived ? await api.conversasArquivadas() : await api.conversas();
      setItems(conversations);
      setSelected((current) => current ? conversations.find((item) => item.id === current.id) ?? current : undefined);
    } catch (error) { onError(error instanceof Error ? error.message : "Falha ao carregar atendimentos."); }
  }, [archived, onError]);

  const refreshSelected = useCallback(async (id: string) => {
    const [history, results, context] = await Promise.all([
      api.mensagens(id), api.classificacoes(id), api.contextoComercial(id),
    ]);
    setMessages(history); setClassifications(results); setCommercialContext(context);
  }, []);

  useEffect(() => { void load(); const timer = window.setInterval(() => void load(), 5000); return () => window.clearInterval(timer); }, [load]);
  useEffect(() => {
    if (role !== "ADMINISTRADOR") return;
    void api.whatsappConfiguracao().then((config) => {
      setFirstContactTestEnabled(config.primeiro_contato_habilitado);
      setFirstContactBlockReason(config.primeiro_contato_motivo ?? "Envio individual habilitado.");
    }).catch(() => {
      setFirstContactTestEnabled(false);
      setFirstContactBlockReason("Não foi possível consultar a autorização. Atualize a página e tente novamente.");
    });
  }, [role]);

  async function selectConversation(item: Conversa) {
    setSelected(item);
    try { await refreshSelected(item.id); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha ao carregar histórico da conversa."); }
  }
  async function sendOffer(message: Mensagem, retry = false) {
    if (!selected || busy) return;
    const question = retry
      ? `Confira no WhatsApp de ${selected.cliente_nome} se a mensagem anterior chegou. Confirmando, será feito um único reenvio.`
      : `Enviar esta oferta de homologação uma vez pelo WhatsApp para ${selected.cliente_nome}, ${phone(selected.cliente_telefone)}?`;
    if (!window.confirm(question)) return;
    setBusy(true);
    try { await api.primeiroContato(message.id, retry); await load(); await refreshSelected(selected.id); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha no envio individual."); }
    finally { setBusy(false); }
  }
  async function submitIncoming(event: FormEvent) {
    event.preventDefault(); if (!selected || !reply.trim() || busy) return;
    setBusy(true);
    try { const incoming = await api.responder(selected.id, reply.trim()); setReply(""); await api.classificar(selected.id, incoming.id); await load(); await refreshSelected(selected.id); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha ao registrar e classificar a resposta."); }
    finally { setBusy(false); }
  }
  async function submitOperator(event: FormEvent) {
    event.preventDefault(); if (!selected || !reply.trim() || busy) return;
    setBusy(true);
    try { await api.mensagemOperador(selected.id, reply.trim()); setReply(""); await refreshSelected(selected.id); await load(); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha ao registrar mensagem."); }
    finally { setBusy(false); }
  }
  async function performAction(action: "assumir" | "finalizar") {
    if (!selected || busy) return;
    setBusy(true);
    try { await api[action](selected.id); setShowFinalizeModal(false); await load(); await refreshSelected(selected.id); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha ao atualizar atendimento."); }
    finally { setBusy(false); }
  }
  async function archiveConversation() {
    if (!selected || busy || !window.confirm("A conversa sairá da fila principal, mas o histórico será preservado.")) return;
    setBusy(true);
    try { await api.arquivarConversa(selected.id); setSelected(undefined); await load(); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha ao arquivar conversa."); }
    finally { setBusy(false); }
  }

  const filtered = useMemo(() => items.filter((item) => {
    const stateMatches = filter === "TODAS" || (filter === "FINALIZADAS" ? ["FINALIZADO", "NAO_CONTATAR"].includes(item.estado) : item.estado === filter);
    if (!stateMatches) return false;
    const query = normalize(search.trim());
    return !query || normalize(item.cliente_nome).includes(query) || normalize(item.cliente_telefone).includes(query);
  }), [filter, items, search]);
  const count = (state: ConversationState) => state === "FINALIZADO"
    ? items.filter((item) => ["FINALIZADO", "NAO_CONTATAR"].includes(item.estado)).length
    : items.filter((item) => item.estado === state).length;
  const metrics = role === "ADMINISTRADOR"
    ? ["AGUARDANDO_HUMANO", "INTERESSE_DETECTADO", "ATENDIMENTO_HUMANO", "FINALIZADO"] as const
    : ["AGUARDANDO_HUMANO", "INTERESSE_DETECTADO", "ATENDIMENTO_HUMANO"] as const;
  const visibleFilters = role === "ADMINISTRADOR" ? adminFilters : sellerFilters;
  const canClassify = !!selected && ["PROMOCAO_ENVIADA", "AGUARDANDO_RESPOSTA"].includes(selected.estado);
  const canSendHomologationOffer = !!selected && ["PROMOCAO_ENVIADA", "AGUARDANDO_RESPOSTA", "INTERESSE_DETECTADO"].includes(selected.estado);
  const latestSimulatedOfferId = messages
    .filter((message) => message.direcao === "SAIDA" && message.modo === "SIMULADA" && Boolean(message.campanha_id))
    .reduce<Mensagem | undefined>((latest, message) => !latest || Date.parse(message.created_at) > Date.parse(latest.created_at) ? message : latest, undefined)?.id;
  const canAssume = !!selected && ["INTERESSE_DETECTADO", "AGUARDANDO_HUMANO"].includes(selected.estado);
  const canFinalize = !!selected && selected.estado === "ATENDIMENTO_HUMANO" && (role === "ADMINISTRADOR" || selected.vendedor_id === userId);

  return <div className="attendance-page">
    <div className="attendance-metrics">{metrics.map((state) => <button className="metric-button" key={state} onClick={() => setFilter(state === "FINALIZADO" ? "FINALIZADAS" : state)} aria-label={`Filtrar por ${stateLabels[state]}`}><Card title={stateLabels[state]} value={String(count(state))} tone={state === "INTERESSE_DETECTADO" ? "green" : state === "FINALIZADO" ? "slate" : "amber"} /></button>)}</div>
    <div className="filter-bar"><div><strong>Fila de atendimento</strong><span>{filtered.length} conversa(s) encontrada(s)</span></div><div className="filter-list">{role === "ADMINISTRADOR" && <button className="filter-chip" onClick={() => setArchived((value) => !value)}>{archived ? "Voltar à fila" : "Arquivadas"}</button>}{visibleFilters.map((option) => <button className={filter === option.key ? "filter-chip active" : "filter-chip"} key={option.key} onClick={() => setFilter(option.key)}>{option.label}</button>)}</div></div>
    <div className="inbox-layout">
      <section className="panel inbox-column"><div className="panel-heading"><div><h2>Conversas</h2><p>Conversas recentes</p></div><span className="queue-label">Fila atual</span></div><label className="conversation-search"><span className="sr-only">Pesquisar por nome ou telefone</span><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Buscar cliente ou telefone" aria-label="Buscar cliente ou telefone" /></label><ConversationList items={filtered} selectedId={selected?.id} onSelect={(item) => void selectConversation(item)} /></section>
      <section className="panel chat-column">{selected ? <>
        <div className="chat-header"><span className="avatar avatar-large">{initials(selected.cliente_nome)}</span><div><h2>{selected.cliente_nome}</h2><p>{phone(selected.cliente_telefone)} · <Badge value={stateLabels[selected.estado]} /></p></div><div className="chat-header-action">{archived && role === "ADMINISTRADOR" ? null : selected.estado === "FINALIZADO" && role === "ADMINISTRADOR" ? <button className="small-button" disabled={busy} onClick={() => void archiveConversation()}>Arquivar conversa</button> : null}{canAssume && <button className="primary" disabled={busy} onClick={() => void performAction("assumir")}>{busy ? "Processando..." : "Assumir atendimento"}</button>}{canFinalize && <button className="small-button" disabled={busy} onClick={() => setShowFinalizeModal(true)}>Finalizar</button>}</div></div>
        <div className="chat-history" aria-live="polite">{messages.length === 0 ? <EmptyState message="Nenhuma mensagem registrada." /> : visibleConversationMessages(messages).map((message) => <div key={message.id}><MessageBubble message={message} />{role === "ADMINISTRADOR" && firstContactTestEnabled && canSendHomologationOffer && message.direcao === "SAIDA" && message.modo === "SIMULADA" && Boolean(message.campanha_id) && message.conversa_id === selected.id && (() => { const first = messages.find((candidate) => candidate.origem_id === `primeiro:${message.id}`); const retry = messages.some((candidate) => candidate.origem_id === `reenvio:${message.id}`); if (!first) return message.id === latestSimulatedOfferId ? <button className="small-button" disabled={busy} onClick={() => void sendOffer(message)}>Enviar oferta de homologação pelo WhatsApp</button> : null; if (!retry && ["FALHA", "INCERTO", "ACEITO_API"].includes(first.status_envio ?? "")) return <button className="small-button" disabled={busy} onClick={() => void sendOffer(message, true)}>Reenviar uma vez (verifique o WhatsApp)</button>; return null; })()}</div>)}</div>
        {role === "ADMINISTRADOR" && !firstContactTestEnabled && selected.estado === "PROMOCAO_ENVIADA" && messages.some((message) => message.direcao === "SAIDA" && Boolean(message.campanha_id)) && <p className="maintenance-error" role="status">{firstContactBlockReason}</p>}
        {(canClassify || canFinalize) && <form className="chat-composer" onSubmit={canClassify ? submitIncoming : submitOperator}><div className="composer-field"><input disabled={busy} value={reply} onChange={(event) => setReply(event.target.value)} placeholder={canClassify ? "Resposta fictícia do cliente" : "Mensagem simulada do vendedor"} aria-label={canClassify ? "Resposta fictícia do cliente" : "Mensagem simulada do vendedor"} /><small>{canClassify ? "Homologação: a resposta será classificada pela IA." : `Simulação de atendimento por ${selected.vendedor_nome ?? "vendedor"}.`}</small></div><button className="primary" disabled={busy || !reply.trim()}>{busy ? "Processando..." : canClassify ? "Classificar" : "Enviar simulação"}</button></form>}
        {canFinalize && userId && <WhatsAppReply conversationId={selected.id} userId={userId} responsibleVendorId={selected.vendedor_id ?? ""} onSent={() => refreshSelected(selected.id)} onError={onError} />}
        {showFinalizeModal && <Modal title="Finalizar atendimento?" onClose={() => { if (!busy) setShowFinalizeModal(false); }}><p className="modal-copy">O atendimento será encerrado. O histórico continuará disponível para consulta.</p><div className="modal-actions"><button className="ghost" disabled={busy} onClick={() => setShowFinalizeModal(false)}>Cancelar</button><button className="primary" disabled={busy} onClick={() => void performAction("finalizar")}>{busy ? "Finalizando..." : "Confirmar finalização"}</button></div></Modal>}
      </> : <div className="chat-empty"><span className="empty-icon">?</span><h2>Selecione uma conversa</h2><p>Escolha um atendimento na fila para visualizar o histórico.</p></div>}</section>
      <aside className="panel context-column"><div className="panel-heading"><div><h2>Detalhes</h2><p>Informações do atendimento</p></div></div><ConversationDetails selected={selected} classifications={classifications} commercialContext={commercialContext} /></aside>
    </div>
  </div>;
}

export function AtendimentosPage({ onError, role, userId }: { onError: (message: string) => void; role: UserRole; userId?: string | null }) {
  return <>{role === "ADMINISTRADOR" && <><PromotionalPendingQueue onError={onError} /><ReviewQueue onError={onError} /></>}<AtendimentosCore onError={onError} role={role} userId={userId} /></>;
}
