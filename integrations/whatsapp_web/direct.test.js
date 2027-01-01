import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import {resolveIndividual, receiptFor, matchesInbound, createOneShotPermit} from "./direct.js";

test("permissão individual limita telefone, texto e uma tentativa", () => {
  const phone = "+5511999999999", text = "mensagem ficticia";
  const digest = crypto.createHash("sha256").update(text).digest("hex");
  const allow = createOneShotPermit(phone, digest);
  assert.equal(allow("+5511888888888", text), false);
  assert.equal(allow(phone, "outro texto"), false);
  assert.equal(allow(phone, text), true);
  assert.equal(allow(phone, text), false);
  assert.equal(createOneShotPermit("", "")(phone, text), false);
});

test("entrada somente do contato individual resolvido, inclusive por LID", async () => {
  const jid = "123456789@s.whatsapp.net";
  const mapping = {getPNForLID: async lid => lid === "123@lid" ? jid : null};
  const key = {id:"test", fromMe:false, remoteJid:jid};
  assert.equal(await matchesInbound(key, jid, mapping), true);
  assert.equal(await matchesInbound({...key, remoteJid:"123@lid"}, jid, mapping), true);
  assert.equal(await matchesInbound({...key, remoteJid:"556196357777@s.whatsapp.net"}, "5561996357777@s.whatsapp.net", mapping), true);
  assert.equal(await matchesInbound({...key, remoteJid:"123@lid", remoteJidAlt:"556196357777@s.whatsapp.net"}, "5561996357777@s.whatsapp.net", mapping), true);
  for (const diff of [{remoteJid:"124@lid"}, {remoteJid:"123@g.us", remoteJidAlt:jid},
                      {remoteJid:"123@newsletter"}, {participant:jid}, {fromMe:true}]) {
    assert.equal(await matchesInbound({...key, ...diff}, jid, mapping), false);
  }
});

test("somente destino individual devolvido pela consulta do telefone exato", async () => {
  const phone = "+5561990001111";
  for (const [jid, ok] of [["5561990001111@s.whatsapp.net",true],["556190001111@s.whatsapp.net",true],
                           ["5561990001111@g.us",false],["5561980001111@s.whatsapp.net",false]]) {
    const sock = {onWhatsApp: async query => {
      assert.equal(query, phone); return [{jid, exists:true}];
    }};
    assert.equal(await resolveIndividual(sock, phone), ok ? jid : null);
  }
  assert.equal(await resolveIndividual({onWhatsApp:async()=>[]}, phone), null);
});

test("recibo de aparelho individual, nunca de grupo nem de outro envio", () => {
  const key = {fromMe:true,remoteJid:"123456789@lid",id:"3EB0CCA0"+"A".repeat(20)};
  const update = {status:3,messageTimestamp:12345};
  assert.equal(receiptFor({key,update}).status,"delivered");
  assert.equal(receiptFor({key:{...key,remoteJid:"123456789@g.us"},update}),null);
  assert.equal(receiptFor({key:{...key,fromMe:false},update}),null);
  assert.equal(receiptFor({key,update:{status:2}}).status,"sent");
});
