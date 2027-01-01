import type { Mensagem } from "../../../types/api";

function formatTime(value: string) { return new Date(value).toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }); }
function isOperator(message: Mensagem) { return message.direcao === "SAIDA" && (message.origem_id.startsWith("hml-op-") || message.origem_id.startsWith("wa-out:")); }
function isSimulation(message: Mensagem) { return message.modo === "SIMULADA" || message.origem_id.startsWith("simulacao:") || message.origem_id.startsWith("hml-ui-") || message.origem_id.startsWith("hml-op-"); }

export function MessageBubble({ message }: { message: Mensagem }) {
  const client = message.direcao === "ENTRADA";
  const vendor = !client && (Boolean(message.autor_nome) || isOperator(message));
  const origin = client ? "Cliente" : vendor ? message.autor_nome ?? "Vendedor" : "Central";
  const labels: Record<string,string> = { SOLICITADO:"Solicitado", ACEITO_API:"Aceito pela API — entrega não confirmada", ENVIADO:"Enviado", ENTREGUE:"Entregue", LIDO:"Lido", FALHA:"Falha", INCERTO:"Resultado incerto — conferir antes de reenviar", RECEBIDA:"Recebida" };
  const status = isSimulation(message) ? "Simulação" : labels[message.status_envio ?? ""] ?? message.status_envio ?? "Status não informado";
  return <div className={`message-row ${client ? "from-client" : "from-center"}`} data-testid={`message-${message.id}`} data-message-id={message.id}><div className={`message-bubble ${client ? "incoming" : vendor ? "vendor" : "outgoing"}`}><small><strong>{origin}</strong> · {formatTime(message.created_at)} · {status}</small><p>{message.conteudo}</p>{vendor && <span className="message-context">Atendimento humano</span>}</div></div>;
}
