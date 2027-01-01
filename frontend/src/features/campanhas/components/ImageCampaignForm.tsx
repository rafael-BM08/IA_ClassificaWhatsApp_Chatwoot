import { useEffect, useRef, useState } from "react";
import type { Cliente } from "../../../types/api";

export function ImageCampaignForm({ clients, busy, sendEnabled, managementReady, onCreate, onError }: {
  clients: Cliente[]; busy: boolean; sendEnabled: boolean; managementReady: boolean;
  onCreate: (images: string[], recipients: string[], inicioEm: string | null, fimEm: string | null) => Promise<void>;
  onError: (message: string) => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [previews, setPreviews] = useState<string[]>([]);
  const [recipients, setRecipients] = useState<string[]>([]);
  const [inicioEm, setInicioEm] = useState("");
  const [fimEm, setFimEm] = useState("");
  const [search, setSearch] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const submitting = useRef(false);
  useEffect(() => {
    const urls = files.map((file) => URL.createObjectURL(file));
    setPreviews(urls);
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, [files]);
  const visible = clients.filter((client) => client.autorizado_mensagens_teste && client.elegivel_para_simulacao && `${client.nome} ${client.telefone_e164}`.toLowerCase().includes(search.toLowerCase()));
  async function submit() {
    if (!files.length || !recipients.length || busy || !sendEnabled || submitting.current) return;
    if (inicioEm && fimEm && fimEm < inicioEm) { onError("A data final deve ser igual ou posterior à inicial."); return; }
    submitting.current = true;
    try {
      const images = await Promise.all(files.map((file) => new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
      reader.onerror = () => reject(new Error("Falha ao ler a imagem"));
      reader.readAsDataURL(file);
      })));
      await onCreate(images, recipients, inicioEm || null, fimEm || null);
      setFiles([]); setRecipients([]); setSearch("");
      setInicioEm(""); setFimEm("");
      if (inputRef.current) inputRef.current.value = "";
    } finally { submitting.current = false; }
  }
  return <section className="panel campaign-form-panel image-campaign-form" aria-label="Teste com imagens da oferta">
    <h2>Teste com destinatários escolhidos</h2>
    <p className="muted">Escolha até quatro fotos e quatro contatos autorizados. Cada contato receberá as fotos separadamente, na ordem anexada. Se escolher início futuro, a campanha será salva e o envio deverá ser iniciado pelo histórico nessa data.</p>
    {managementReady && <div className="two-columns"><label>Data de início<input type="date" value={inicioEm} onChange={(event) => setInicioEm(event.target.value)} disabled={busy} /></label><label>Data de fim<input type="date" min={inicioEm || undefined} value={fimEm} onChange={(event) => setFimEm(event.target.value)} disabled={busy} /></label></div>}
    <label>Imagens da oferta (JPG, PNG ou WebP, até 3 MB cada)
      <input ref={inputRef} type="file" multiple accept="image/jpeg,image/png,image/webp" onChange={(event) => {
        const selected = Array.from(event.target.files ?? []);
        if (!selected.length || selected.length > 4 || selected.some((file) => !["image/jpeg", "image/png", "image/webp"].includes(file.type) || !file.size || file.size > 3 * 1024 * 1024)) {
          onError("Escolha de uma a quatro imagens JPG, PNG ou WebP de até 3 MB cada."); setFiles([]); event.target.value = ""; return;
        }
        setFiles(selected);
      }} />
    </label>
    {previews.map((url, index) => <div key={url}><strong>Foto {index + 1}</strong><img className="campaign-image-preview" src={url} alt={`Prévia da foto ${index + 1}`} /></div>)}
    <label>Pesquisar destinatário autorizado<input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Nome ou telefone" /></label>
    <div className="recipient-picker">{visible.length ? visible.map((client) => <label className="recipient-option" key={client.id}>
      <input type="checkbox" checked={recipients.includes(client.id)} disabled={busy || (recipients.length >= 4 && !recipients.includes(client.id))} onChange={() => setRecipients(recipients.includes(client.id) ? recipients.filter((id) => id !== client.id) : [...recipients, client.id])} />
      <span><strong>{client.nome}</strong><small>Autorizado para homologação</small></span>
    </label>) : <p className="muted">Nenhum destinatário autorizado encontrado.</p>}</div>
    <p className="selection-count">{recipients.length} de 4 destinatários selecionados</p>
    {!sendEnabled && <p role="status" className="muted">O envio real está desabilitado. Ative a homologação antes do teste.</p>}
    <button type="button" className="primary" disabled={busy || !sendEnabled || !files.length || !recipients.length} onClick={() => void submit().catch((error) => onError(error instanceof Error ? error.message : "Falha ao criar campanha"))}>{busy ? "Solicitando envio..." : "Criar campanha e enviar fotos"}</button>
  </section>;
}
