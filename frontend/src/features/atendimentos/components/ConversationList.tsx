import { Badge, EmptyState } from "../../../components/ui";
import type { Conversa, ConversationState } from "../../../types/api";

export const stateLabels: Record<ConversationState, string> = { PROMOCAO_ENVIADA: "Promoção registrada", AGUARDANDO_RESPOSTA: "Aguardando resposta", INTERESSE_DETECTADO: "Interesse detectado", AGUARDANDO_HUMANO: "Aguardando humano", ATENDIMENTO_HUMANO: "Em atendimento", FINALIZADO: "Finalizado", NAO_CONTATAR: "Finalizado · não contatar" };

function initials(value: string) { return value.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase(); }
function formatTime(value?: string) { return value ? new Date(value).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) : "—"; }

export function ConversationList({ items, selectedId, onSelect }: { items: Conversa[]; selectedId?: string; onSelect: (item: Conversa) => void }) {
  return items.length === 0 ? <EmptyState message="Nenhuma conversa encontrada." /> : <div className="conversation-list">{items.map((item) => <button className={`conversation-row ${selectedId === item.id ? "selected" : ""}`} data-testid={`conversation-${item.id}`} data-conversation-id={item.id} key={item.id} onClick={() => onSelect(item)}><span className="avatar avatar-conversation">{initials(item.cliente_nome)}</span><span className="conversation-copy"><strong title={item.cliente_nome}>{item.cliente_nome}</strong><small title={item.ultima_mensagem ?? "Sem mensagem"}>{item.ultima_mensagem ?? "Sem mensagem"}</small><span><Badge value={stateLabels[item.estado]} />{item.vendedor_nome && <em title={item.vendedor_nome}>{item.vendedor_nome}</em>}</span></span><time dateTime={item.ultima_mensagem_em ?? item.created_at} title={formatDate(item.created_at)}>{formatTime(item.ultima_mensagem_em)}</time></button>)}</div>;
}

function formatDate(value: string) { return new Date(value).toLocaleString("pt-BR"); }
