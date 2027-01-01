import assert from "node:assert/strict";
import test from "node:test";

import { visibleConversationMessages } from "../src/features/atendimentos/conversationMessages.ts";

const source = { id: "sim-1", origem_id: "simulacao:c:cliente", modo: "SIMULADA", conteudo: "Oferta em imagem" };

test("oculta a origem simulada quando a primeira foto possui tentativa", () => {
  const first = { id: "real-1", origem_id: "primeiro:sim-1", modo: "WHATSAPP_WEB", conteudo: "Oferta em imagem (homologação)" };
  const extra = { id: "real-2", origem_id: "campanha-foto:sim-1:1", modo: "WHATSAPP_WEB", conteudo: "Oferta em imagem (continuação)" };
  assert.deepEqual(visibleConversationMessages([source, first, extra]), [first, extra]);
});

test("mantém simulação sem tentativa real e outras mensagens", () => {
  assert.deepEqual(visibleConversationMessages([source]), [source]);
  const other = { ...source, id: "text-1", conteudo: "Oferta de texto" };
  const attempt = { id: "real-1", origem_id: "primeiro:text-1", conteudo: "Oferta de texto" };
  assert.deepEqual(visibleConversationMessages([other, attempt]), [other, attempt]);
});
