import { useEffect, useState } from "react";
import { api } from "../../../services/api";
import { newOriginId } from "../../../services/ids";

export function WhatsAppReply({ conversationId, userId, responsibleVendorId, recipient = "", onSent, onError }: { conversationId: string; userId: string; responsibleVendorId: string; recipient?: string; onSent: () => Promise<void>; onError: (message: string) => void }) {
  const [config, setConfig] = useState<{ provedor: string; habilitado: boolean; envio_externo_habilitado: boolean; estado_conexao: string }>();
  const [configError, setConfigError] = useState(false);
  const [targetRecipient, setTargetRecipient] = useState(recipient);
  const [text, setText] = useState(""); const [confirm, setConfirm] = useState(false); const [busy, setBusy] = useState(false); const [notice, setNotice] = useState("");
  useEffect(() => {
    let active = true;
    const refresh = () => { void api.whatsappConfiguracao().then((value) => { if (active) { setConfig(value); setConfigError(false); } }).catch(() => { if (active) { setConfig(undefined); setConfigError(true); } }); };
    refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);
  useEffect(() => { void api.conversas().then((items) => { const conversation = items.find((item) => item.id === conversationId); if (conversation) setTargetRecipient(conversation.cliente_telefone); }).catch(() => undefined); }, [conversationId]);
  useEffect(() => { setText(""); setConfirm(false); setNotice(""); }, [conversationId]);
  async function submit() {
    if (busy || !text.trim() || !confirm) return; setBusy(true); setNotice("");
    const storageKey=`wa-pending:${userId}:${conversationId}`;
    try {
      const body=text.trim(); const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(body)))).map((b) => b.toString(16).padStart(2,"0")).join("");
      const stored=sessionStorage.getItem(storageKey);
      let pending = stored ? JSON.parse(stored) as { key: string; hash: string } : undefined;
      let authorization = "";
      if (pending && pending.hash !== hash) {
        const previousKey = pending.key;
        const history = await api.mensagens(conversationId);
        const previous = history.find((message) => message.origem_id === `wa-out:${userId}:${previousKey}`);
        if (previous) {
          const status = previous.status_envio ?? "registrada";
          throw new Error(`A tentativa anterior ja consta no historico (${status}). Confira o resultado antes de enviar outro texto.`);
        }
        sessionStorage.removeItem(storageKey);
        pending = undefined;
      }
      pending ??= { key: newOriginId(), hash };
      sessionStorage.setItem(storageKey,JSON.stringify(pending));
      if (config?.provedor === "WHATSAPP_WEB") {
        if (!responsibleVendorId) throw new Error("Esta conversa ainda nao tem vendedor responsavel para autorizar a resposta.");
        const created = await api.criarAutorizacaoWhatsApp({ conversa_id: conversationId, vendedor_id: responsibleVendorId, destinatario_e164: targetRecipient, conteudo: body, validade_segundos: 300 });
        authorization = created.id;
      }
      const result=await api.whatsappEnviar({ conversa_id:conversationId, chave:pending.key, conteudo:body, confirmar:true, autorizacao_id: config?.provedor === "WHATSAPP_WEB" ? authorization : undefined });
      sessionStorage.removeItem(storageKey); setText(""); setConfirm(false);
      setNotice(result.modo === "SIMULADA" ? "Simulação registrada. Nenhuma mensagem externa enviada." : "Solicitação registrada. Consulte o status no histórico; aceitação não comprova entrega."); await onSent();
    } catch (error) {
      const message = error instanceof Error ? error.message : "Falha na solicitacao. Confira o historico antes de reenviar.";
      if (message.includes("WHATSAPP_WEB_REJEITADO_409")) {
        sessionStorage.removeItem(storageKey);
        onError("O WhatsApp Web esta desconectado. Nenhuma mensagem foi enviada. Peça a um administrador para reconectar em Configuracoes e tente novamente.");
      } else onError(message);
    } finally { setBusy(false); }
  }
  const canSend=Boolean(config?.habilitado && (config.provedor === "SIMULADO" || (config.envio_externo_habilitado && config.estado_conexao === "conectado")));
  const provider = config?.provedor;
  const connectionLabel = provider === "WHATSAPP_WEB" ? `Conexão: ${config?.estado_conexao ?? "desconhecida"}` : provider ? "Canal local" : "Canal indisponível";
  return <section className="panel" aria-label="Resposta manual pelo canal WhatsApp" data-testid="whatsapp-reply"><h3>Canal WhatsApp - {provider === "SIMULADO" ? "Simulação" : provider === "WHATSAPP_WEB" ? "Homologação real" : "Configuração"}</h3><p>{connectionLabel} · Destino: <strong>{maskPhone(targetRecipient)}</strong></p>{provider === "WHATSAPP_WEB" && config?.estado_conexao !== "conectado" && <p role="status">WhatsApp Web desconectado. Um administrador deve reconectar em Configuracoes; a conexao e compartilhada com vendedores.</p>}<p>{canSend ? "Este painel envia respostas individuais de atendimento humano ao celular de teste autorizado. Ofertas de homologação exigem ação separada do administrador." : "O canal ainda não aparece como pronto. Você pode tentar enviar; a API valida a autorização e informa se falta algum requisito."}</p>{configError && <p role="status">Não foi possível consultar a configuração do canal agora.</p>}{notice && <p role="status">{notice}</p>}{provider === "WHATSAPP_WEB" && <p>O sistema gera a autorização temporária vinculada ao texto e cliente selecionado.</p>}<label htmlFor="wa-reply-text">Texto da resposta<textarea id="wa-reply-text" maxLength={4096} disabled={busy} value={text} onChange={(e) => setText(e.target.value)} /></label><label><input type="checkbox" disabled={busy} checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />{provider === "SIMULADO" ? "Confirmo esta simulação individual" : "Confirmo que este envio individual está autorizado ao celular de teste"}</label><button className="primary" disabled={busy || !confirm || !text.trim()} onClick={() => void submit()}>{busy ? "Registrando..." : provider === "SIMULADO" ? "Simular resposta WhatsApp" : "Enviar resposta WhatsApp autorizada"}</button></section>;
}

function maskPhone(value: string) {
  const digits = value.replace(/\D/g, "");
  if (digits.length < 4) return "destino autorizado";
  return `••••${digits.slice(-4)}`;
}
