export function CampaignPreview({ message, itemCount, recipientCount, loading, mode, onModeChange, allowModeChange = true }: { message: string; itemCount: number; recipientCount: number; loading?: boolean; mode: "SIMULACAO" | "REAL"; onModeChange: (mode: "SIMULACAO" | "REAL") => void; allowModeChange?: boolean }) {
  return <aside className="campaign-preview-panel">
    <div className="campaign-preview-header"><div><span className="header-kicker">Prévia comercial</span><h2>Mensagem promocional</h2></div>
      {allowModeChange ? <div className="campaign-mode-switch" role="group" aria-label="Modo da campanha"><button type="button" className={mode === "SIMULACAO" ? "active" : ""} aria-pressed={mode === "SIMULACAO"} onClick={() => onModeChange("SIMULACAO")}>Simulação</button><button type="button" className={mode === "REAL" ? "active real" : ""} aria-pressed={mode === "REAL"} onClick={() => onModeChange("REAL")}>Envio real</button></div> : <span className="status-pill">{mode === "REAL" ? "Envio real" : "Simulação"}</span>}
    </div>
    <div className="campaign-preview-meta"><span>{itemCount} produto(s)</span><span>{recipientCount} destinatário(s)</span></div>
    <div className="whatsapp-preview"><div className="whatsapp-preview-top">Central Comercial AV <small>{mode === "SIMULACAO" ? "Simulação" : "Envio real"}</small></div><p>{loading ? "Compondo mensagem..." : message || "Selecione itens e informe o texto de abertura para visualizar a composição."}</p></div>
    <p className="preview-footnote">{mode === "REAL" ? "O envio exige confirmação e verifica cada contato autorizado antes da tentativa." : "Simulação de homologação. Nenhuma mensagem real será enviada."}</p>
  </aside>;
}
