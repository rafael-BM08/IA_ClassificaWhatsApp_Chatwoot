import type { Mensagem } from "../../types/api";

// A oferta simulada serve como origem idempotente da primeira foto. Quando a
// tentativa real existe, ela não representa uma quarta mensagem no WhatsApp.
export function visibleConversationMessages(messages: Mensagem[]): Mensagem[] {
  const firstAttempts = new Set(messages.filter((message) => message.origem_id.startsWith("primeiro:")
    && message.conteudo === "Oferta em imagem (homologação)").map((message) => message.origem_id));
  return messages.filter((message) => !(message.modo === "SIMULADA"
    && firstAttempts.has(`primeiro:${message.id}`)));
}
