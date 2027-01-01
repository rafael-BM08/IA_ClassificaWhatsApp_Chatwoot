import assert from "node:assert/strict";
import test from "node:test";

import { ImageCampaignFlowError, runImageCampaign } from "../src/features/campanhas/imageCampaignFlow.ts";

test("imagem cria, simula todos os destinatários e solicita envio uma vez", async () => {
  const calls = [];
  const result = await runImageCampaign({
    create: async (data) => { calls.push(["create", data.destinatarios]); return { id: "campaign-1" }; },
    simulate: async (id) => { calls.push(["simulate", id]); return { destinatarios_simulados: 2 }; },
    send: async (id) => { calls.push(["send", id]); return { enviados: ["message-1"], ja_tentados: [], falhas: [] }; },
  }, "image-data", ["client-1", "client-2"]);
  assert.deepEqual(calls, [["create", ["client-1", "client-2"]], ["simulate", "campaign-1"], ["send", "campaign-1"]]);
  assert.equal(result.campaignId, "campaign-1");
});

test("não envia quando a simulação não confirma todos os destinatários", async () => {
  let sendCalls = 0;
  await assert.rejects(runImageCampaign({
    create: async () => ({ id: "campaign-2" }),
    simulate: async () => ({ destinatarios_simulados: 1, destinatarios_ignorados: 1 }),
    send: async () => { sendCalls += 1; return { enviados: [], ja_tentados: [], falhas: [] }; },
  }, "image-data", ["client-1", "client-2"]), (error) => {
    assert.ok(error instanceof ImageCampaignFlowError);
    assert.equal(error.campaignId, "campaign-2");
    return true;
  });
  assert.equal(sendCalls, 0);
});
