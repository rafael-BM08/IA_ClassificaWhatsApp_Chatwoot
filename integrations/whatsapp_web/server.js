import http from "node:http";
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import makeWASocket, { Browsers, DisconnectReason, fetchLatestWaWebVersion, useMultiFileAuthState } from "@whiskeysockets/baileys";
import QRCode from "qrcode";
import pino from "pino";
import { buildPhotoMessage } from "./photo-message.js";
import { resolveIndividual, receiptFor, matchesInbound, createOneShotPermit } from "./direct.js";
import { createConnectionGuard, createQrPublisher, resolveLiveWhatsAppVersion, shouldResumeSavedSession } from "./connection-state.js";

// Dependências de sessão podem imprimir objetos criptográficos diretamente no console.
// Indicadores de falha permanecem disponíveis no status local, sem esses objetos.
for (const method of ["log", "info", "warn", "error", "debug"]) console[method] = () => {};
const baileysLogger = pino({ level: "silent" });

const port = Number(process.env.CENTRAL_AV_WHATSAPP_WEB_PORT || 8025);
const token = process.env.CENTRAL_AV_WHATSAPP_WEB_CONTROL_TOKEN || "";
const eventSecret = process.env.CENTRAL_AV_WHATSAPP_WEB_EVENT_SECRET || "";
const backendUrl = (process.env.CENTRAL_AV_WHATSAPP_WEB_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const sessionDir = process.env.CENTRAL_AV_WHATSAPP_WEB_SESSION_DIRECTORY || "C:/ProgramData/CentralComercialAV/whatsapp-web-session";
let socket;
let reconnectTimer;
const connectionGuard = createConnectionGuard();
const inboundPhone = process.env.CENTRAL_AV_WHATSAPP_WEB_INBOUND_PHONE || "";
const oneShotPermit = createOneShotPermit(process.env.CENTRAL_AV_WHATSAPP_WEB_ONESHOT_PHONE, process.env.CENTRAL_AV_WHATSAPP_WEB_ONESHOT_SHA256);
let inboundIdentity;
const state = { status: "desconectado", qr: null, connectedPhone: null, lastConnection: null, lastDisconnect: null, disconnectCode: null, error: null, started: false, lastEvent: null, lastForwarded: null, lastFailure: null, pendingEvents: 0 };
const qrPublisher = createQrPublisher(
  (payload, options) => QRCode.toDataURL(payload, options),
  dataUrl => { if (state.status === "aguardando_qr") state.qr = dataUrl; },
  () => {
    state.status = "erro";
    state.qr = null;
    state.error = "Não foi possível gerar o QR Code. Encerre a sessão e tente novamente.";
  },
);

function auth(req) {
  const value = req.headers.authorization || "";
  const expected = `Bearer ${token}`;
  const a = Buffer.from(value);
  const b = Buffer.from(expected);
  return Boolean(token) && a.length === b.length && crypto.timingSafeEqual(a, b);
}
function json(res, code, value) {
  res.writeHead(code, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
  res.end(JSON.stringify(value));
}
function publicState() {
  return { estado: state.status, inboundOnly: Boolean(inboundPhone), inboundReady: Boolean(inboundIdentity), qr: state.qr, connectedPhone: state.connectedPhone ? `...${state.connectedPhone.slice(-4)}` : null, lastConnection: state.lastConnection, lastDisconnect: state.lastDisconnect, codigoDesconexao: state.disconnectCode, erro: state.error, started: state.started, lastEvent: state.lastEvent, lastForwarded: state.lastForwarded, lastFailure: state.lastFailure, pendingEvents: state.pendingEvents };
}
function parseBody(req) {
  return new Promise((resolve, reject) => {
    let body = "";
    req.on("data", chunk => { body += chunk; if (body.length > 4 * 1024 * 1024 + 4096) { req.destroy(); reject(new Error("payload grande")); } });
    req.on("end", () => { try { resolve(JSON.parse(body || "{}")); } catch { reject(new Error("json inválido")); } });
    req.on("error", reject);
  });
}
async function sendEvent(value) {
  const body = Buffer.from(JSON.stringify(value));
  const signature = "sha256=" + crypto.createHmac("sha256", eventSecret).update(body).digest("hex");
  let response;
  try {
    response = await fetch(`${backendUrl}/webhooks/whatsapp/events`, { method: "POST", headers: { "Content-Type": "application/json", "X-Central-WhatsApp-Web-Signature": signature }, body, signal: AbortSignal.timeout(8000) });
  } catch (error) {
    const code = error?.cause?.code || error?.code || "FALHA_REDE";
    throw new Error(`backend_network_${String(code).replace(/[^A-Z0-9_]/gi, "").slice(0, 32)}`);
  }
  if (!response.ok) throw new Error(`backend_http_${response.status}`);
  let result;
  try { result = await response.json(); } catch { throw new Error("backend_invalid_response"); }
  if (result.recebidos !== 1) throw new Error("backend_event_ignored");
}
async function inboundSenderPhone(key, active) {
  let jid = key.remoteJid;
  if (/^\d+@lid$/.test(jid)) {
    const alternate = key.remoteJidAlt;
    if (typeof alternate === "string" && /^\d+@s\.whatsapp\.net$/.test(alternate)) jid = alternate;
    else {
      try { jid = await active.signalRepository?.lidMapping?.getPNForLID?.(key.remoteJid); } catch {}
    }
  }
  return typeof jid === "string" && /^\d{8,15}@s\.whatsapp\.net$/.test(jid)
    ? `+${jid.slice(0, -"@s.whatsapp.net".length)}`
    : null;
}
async function connect() {
  if (socket || !connectionGuard.begin()) return;
  clearTimeout(reconnectTimer);
  reconnectTimer = null;
  state.started = true; state.status = "autenticando"; state.error = null; state.disconnectCode = null;
  try {
    const waVersionResult = await fetchLatestWaWebVersion({ signal: AbortSignal.timeout(10000) });
    const waVersion = resolveLiveWhatsAppVersion(waVersionResult);
    if (!waVersion) {
      state.started = false;
      state.status = "erro";
      state.error = "Não foi possível consultar a versão atual do WhatsApp Web. Verifique o acesso à internet e tente novamente.";
      return;
    }
    fs.mkdirSync(sessionDir, { recursive: true });
    const { state: authState, saveCreds } = await useMultiFileAuthState(sessionDir);
    socket = makeWASocket({ auth: authState, version: waVersion, browser: Browsers.ubuntu("Central Comercial AV"), logger: baileysLogger, printQRInTerminal: false, syncFullHistory: false, markOnlineOnConnect: false });
    const active = socket;
    socket.ev.on("creds.update", saveCreds);
    socket.ev.on("messages.update", updates => {
      for (const update of updates) {
        const receipt = receiptFor(update);
        if (receipt) void publishReceipt(receipt);
      }
    });
    socket.ev.on("connection.update", ({ connection, lastDisconnect, qr }) => {
      if (connection === "open" && inboundPhone) void resolveIndividual(active, inboundPhone).then(jid => {
        if (socket === active) inboundIdentity = jid;
      }).catch(() => { state.error = "falha ao validar contato individual"; });
      if (connection === "close") inboundIdentity = null;
      if (qr) {
        state.status = "aguardando_qr";
        state.qr = null;
        state.error = null;
        void qrPublisher.render(qr);
      }
      if (connection === "open") { qrPublisher.clear(); state.status = "conectado"; state.qr = null; state.error = null; state.disconnectCode = null; state.lastConnection = new Date().toISOString(); state.connectedPhone = active.user?.id?.split(":")[0] || null; }
      if (connection === "close") {
        qrPublisher.clear(); state.lastDisconnect = new Date().toISOString(); state.connectedPhone = null; state.qr = null; socket = null;
        const code = lastDisconnect?.error?.output?.statusCode;
        state.disconnectCode = Number.isInteger(code) ? code : null;
        if (code === 405) {
          state.status = "erro";
          state.started = false;
          state.error = "WhatsApp recusou a versão do protocolo (405). Atualize a tela e inicie novamente para consultar a versão ativa.";
        }
        else if (code === DisconnectReason.loggedOut || code === DisconnectReason.badSession) {
          state.status = "sessao_encerrada";
          state.started = false;
          state.error = code === DisconnectReason.badSession
            ? "A sessão WhatsApp foi rejeitada. Encerre a sessão salva e inicie novamente para gerar um QR Code novo."
            : "A sessão WhatsApp foi encerrada. Inicie uma nova conexão para gerar outro QR Code.";
        }
        else if (state.started) { state.status = "reconectando"; state.error = code ? `Conexão fechada pelo WhatsApp (código ${code}); tentando novamente.` : "Conexão fechada sem código de motivo; tentando novamente."; clearTimeout(reconnectTimer); reconnectTimer = setTimeout(() => { reconnectTimer = null; void connect().catch(() => { state.status = "erro"; }); }, 2000); }
        else state.status = "desconectado";
      }
    });
    socket.ev.on("messages.upsert", async ({ messages, type }) => {
      state.lastEvent = new Date().toISOString();
      for (const message of messages) {
        console.warn(JSON.stringify({
          event: "messages.upsert",
          type,
          participant: Boolean(message.key?.participant),
          fromMe: Boolean(message.key?.fromMe),
        }));
      }
      if (type !== "notify" && type !== "append") return;
      for (const message of messages) {
        if (message.key.fromMe || message.key.participant || !/^\d+@(lid|s\.whatsapp\.net)$/.test(message.key.remoteJid)) continue;
        if (inboundPhone && !await matchesInbound(message.key, inboundIdentity, active.signalRepository.lidMapping).catch(() => false)) continue;
        const body = message.message?.conversation || message.message?.extendedTextMessage?.text;
        const sender = inboundPhone || await inboundSenderPhone(message.key, active);
        if (typeof body !== "string" || !body.trim() || body.length > 4096 || !/^\+[1-9]\d{7,14}$/.test(sender || "")) continue;
        state.pendingEvents++;
        try {
          await sendEvent({ external_id: message.key.id, from: sender, body, timestamp: Number(message.messageTimestamp || Math.floor(Date.now() / 1000)) });
          state.lastForwarded = new Date().toISOString();
          state.error = null;
        } catch (error) {
          const reason = error?.message || "";
          if (reason.startsWith("backend_network_")) state.error = "API local inacessivel (" + reason.slice(16) + ")";
          else if (reason.startsWith("backend_http_")) state.error = "API local recusou o evento (HTTP " + reason.slice(13) + ")";
          else if (reason === "backend_event_ignored") state.error = "Central ignorou o evento; confirme se o remetente esta ativo e autorizado para homologacao";
          else state.error = "Resposta inesperada da API local";
          state.lastFailure = new Date().toISOString();
        } finally { state.pendingEvents--; }
      }
    });
  } catch (error) {
    socket = null; state.started = false; state.status = "erro"; state.error = "falha de inicialização local";
    throw error;
  } finally {
    connectionGuard.end();
  }
}
async function disconnect(endSession) {
  state.started = false; clearTimeout(reconnectTimer);
  reconnectTimer = null; qrPublisher.clear();
  state.error = null;
  if (socket) { try { endSession ? await socket.logout() : socket.ws.close(); } catch {} socket = null; }
  if (endSession) { try { fs.rmSync(sessionDir, { recursive: true, force: true }); } catch (error) { state.error = `não foi possível limpar a sessão local (${error?.code || "ERRO"})`; } }
  state.status = endSession ? "sessao_encerrada" : "desconectado"; state.qr = null; state.connectedPhone = null;
}
async function publishReceipt(receipt) {
  // Retry only the signed receipt, never the WhatsApp message.
  for (let attempt = 0; attempt < 12; attempt++) {
    try { await sendEvent(receipt); return; }
    catch { await new Promise(resolve => setTimeout(resolve, Math.min(30000, 500 * 2 ** attempt))); }
  }
  state.error = "falha ao registrar recibo de envio";
}
const server = http.createServer(async (req, res) => {
  if (req.url === "/health" && req.method === "GET") return json(res, 200, { status: "ok" });
  if (!auth(req)) return json(res, 401, { detail: "não autorizado" });
  try {
    if (req.url === "/status" && req.method === "GET") return json(res, 200, publicState());
    if (req.url === "/iniciar" && req.method === "POST") { await connect(); return json(res, 200, publicState()); }
    if (req.url === "/desconectar" && req.method === "POST") { await disconnect(false); return json(res, 200, publicState()); }
    if (req.url === "/encerrar-sessao" && req.method === "POST") { await disconnect(true); return json(res, 200, publicState()); }
    if (["/send", "/validar-numero"].includes(req.url) && req.method === "POST") {
      const body = await parseBody(req);
      const active = socket;
      if (!active || state.status !== "conectado") return json(res, 409, {detail:"sessão indisponível"});
      const jid = await resolveIndividual(active, body.phone);
      if (!jid) return json(res, 422, {detail:"WhatsApp não confirmou conta individual para o número cadastrado"});
      if (req.url === "/validar-numero") return json(res, 200, {individual:true, final:jid.split("@")[0].slice(-4)});
      if (typeof body.text !== "string" || !body.text.trim() || body.text.length > 4096) return json(res, 422, {detail:"texto inválido"});
      if (inboundPhone && !oneShotPermit(body.phone, body.text)) return json(res, 403, {detail:"envio individual não autorizado ou já utilizado"});
      if (!inboundPhone) {
      }
      const messageId = "3EB0CCA0" + crypto.randomBytes(10).toString("hex").toUpperCase();
      let message = {text:body.text};
      if (body.image_base64 !== undefined) {
        if (!["image/jpeg", "image/png", "image/webp"].includes(body.image_mime)
            || typeof body.image_base64 !== "string"
            || body.image_base64.length > 4 * 1024 * 1024
            || !/^[A-Za-z0-9+/]+={0,2}$/.test(body.image_base64)) return json(res, 422, {detail:"imagem inválida"});
        const bytes = Buffer.from(body.image_base64, "base64");
        if (!bytes.length || bytes.length > 3 * 1024 * 1024
            || bytes.toString("base64") !== body.image_base64) return json(res, 422, {detail:"imagem inválida"});
        // Send a regular JPEG photo with a thumbnail for WhatsApp's media preview.
        try { message = await buildPhotoMessage(bytes); }
        catch { return json(res, 422, {detail:"imagem inválida"}); }
      }
      const result = await active.sendMessage(jid, message, {messageId});
      return json(res, 200, {external_id:result.key.id});
    }
    return json(res, 404, { detail: "não encontrado" });
  } catch { return json(res, 502, { detail: "serviço WhatsApp Web indisponível" }); }
});
server.listen(port, "127.0.0.1");
// Uma sessão já pareada deve voltar após reiniciar a Central, sem novo QR.
// Uma sessão encerrada remove as credenciais e continua exigindo início manual.
const savedSessionFiles = fs.existsSync(sessionDir) ? fs.readdirSync(sessionDir) : [];
if (shouldResumeSavedSession(savedSessionFiles)) {
  void connect().catch(() => { state.status = "erro"; });
}
