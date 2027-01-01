import test from "node:test";
import assert from "node:assert/strict";
import { createConnectionGuard, createQrPublisher, resolveLiveWhatsAppVersion, shouldResumeSavedSession } from "./connection-state.js";

test("retoma apenas uma sessão WhatsApp com credenciais salvas", () => {
  assert.equal(shouldResumeSavedSession(["creds.json", "app-state-sync-key-1.json"]), true);
  assert.equal(shouldResumeSavedSession([]), false);
  assert.equal(shouldResumeSavedSession(["app-state-sync-key-1.json"]), false);
});

test("uma única inicialização pode ficar ativa por vez", () => {
  const guard = createConnectionGuard();
  assert.equal(guard.begin(), true);
  assert.equal(guard.begin(), false);
  guard.end();
  assert.equal(guard.begin(), true);
});

test("usa somente a revisão ativa obtida do WhatsApp, nunca o fallback antigo", () => {
  assert.deepEqual(resolveLiveWhatsAppVersion({ isLatest: true, version: [2, 3000, 1056670190] }), [2, 3000, 1056670190]);
  assert.equal(resolveLiveWhatsAppVersion({ isLatest: false, version: [2, 3000, 1043857760] }), null);
  assert.equal(resolveLiveWhatsAppVersion({ isLatest: true, version: [2, 3000] }), null);
});

test("QR mais novo invalida a conversão antiga", async () => {
  const published = [];
  const failed = [];
  const pending = new Map();
  const publisher = createQrPublisher((payload) => new Promise((resolve) => pending.set(payload, resolve)), value => published.push(value), () => failed.push(true));
  const oldRender = publisher.render("old");
  const newRender = publisher.render("new");
  pending.get("new")("data:image/png;base64,new");
  await newRender;
  pending.get("old")("data:image/png;base64,old");
  await oldRender;
  assert.deepEqual(published, ["data:image/png;base64,new"]);
  assert.deepEqual(failed, []);
});

test("falha na conversão do QR é reportada", async () => {
  let errorCount = 0;
  const publisher = createQrPublisher(async () => { throw new Error("encode failed"); }, () => assert.fail("não deveria publicar QR"), () => errorCount++);
  await publisher.render("payload");
  assert.equal(errorCount, 1);
});

test("encerrar a sessão invalida qualquer QR ainda sendo convertido", async () => {
  let release;
  const published = [];
  const publisher = createQrPublisher(() => new Promise(resolve => { release = resolve; }), value => published.push(value), () => assert.fail("não deveria falhar"));
  const render = publisher.render("old-session");
  publisher.clear();
  release("data:image/png;base64,old");
  await render;
  assert.deepEqual(published, []);
});
