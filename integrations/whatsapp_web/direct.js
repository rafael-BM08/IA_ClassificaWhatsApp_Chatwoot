import { proto } from "@whiskeysockets/baileys";
import crypto from "node:crypto";

export function createOneShotPermit(phone, contentHash) {
  let consumed = false;
  return (target, content) => {
    if (consumed || !/^\+[1-9]\d{7,14}$/.test(phone || "") || !/^[a-f0-9]{64}$/.test(contentHash || "") || target !== phone || typeof content !== "string") return false;
    const digest = crypto.createHash("sha256").update(content, "utf8").digest("hex");
    if (digest !== contentHash) return false;
    consumed = true;
    return true;
  };
}

export async function resolveIndividual(sock, phone) {
  if (typeof phone !== "string" || !/^\+[1-9]\d{7,14}$/.test(phone)) return null;
  // Query only the registered number. Accept a Brazilian normalization only
  // when WhatsApp itself returns it for that exact lookup.
  const matches = await sock.onWhatsApp(phone);
  if (matches?.length !== 1 || matches[0].exists !== true) return null;
  const digits = phone.slice(1);
  const canonical = digits.replace(/^(55\d{2})9(\d{8})$/, "$1$2");
  const jid = matches[0].jid;
  return [digits, canonical].some(n => jid === n + "@s.whatsapp.net") ? jid : null;
}

function individualVariants(jid) {
  if (typeof jid !== "string" || !jid.endsWith("@s.whatsapp.net")) return [];
  const digits = jid.slice(0, -"@s.whatsapp.net".length);
  if (!/^\d+$/.test(digits)) return [];
  const variants = new Set([digits]);
  if (/^55\d{2}9\d{8}$/.test(digits)) variants.add(digits.replace(/^(55\d{2})9(\d{8})$/, "$1$2"));
  if (/^55\d{2}\d{8}$/.test(digits)) variants.add(digits.replace(/^(55\d{2})(\d{8})$/, "$19$2"));
  return [...variants].map(value => `${value}@s.whatsapp.net`);
}

function sameIndividual(left, right) {
  return individualVariants(left).some(value => individualVariants(right).includes(value));
}

export function receiptFor({key, update}) {
  if (!key?.fromMe || key.participant || !/^\d+(?::\d+)?@(s\.whatsapp\.net|lid)$/.test(key.remoteJid)
      || !/^3EB0CCA0[A-F0-9]{20}$/.test(key.id)) return null;
  const S = proto.WebMessageInfo.Status;
  const status = new Map([[S.SERVER_ACK,"sent"],[S.DELIVERY_ACK,"delivered"],[S.READ,"read"],[S.ERROR,"failed"]]).get(update?.status);
  if (!status) return null;
  return {kind:"receipt", external_id:key.id, status, timestamp:Number(update.messageTimestamp) || Math.floor(Date.now()/1000)};
}

export async function matchesInbound(key, jid, lidMapping) {
  if (!jid || !key?.id || key.fromMe !== false || key.participant) return false;
  if (sameIndividual(key.remoteJid, jid)) return true;
  if (!/^\d+@lid$/.test(key.remoteJid)) return false;
  if (key.remoteJidAlt) return sameIndividual(key.remoteJidAlt, jid);
  if (!lidMapping?.getPNForLID) return false;
  return sameIndividual(await lidMapping.getPNForLID(key.remoteJid), jid);
}
