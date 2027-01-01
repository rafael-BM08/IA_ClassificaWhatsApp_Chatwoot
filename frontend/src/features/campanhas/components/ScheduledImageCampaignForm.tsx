import { useEffect, useRef, useState } from "react";
import { newOriginId } from "../../../services/ids";

const maxBytes = 3 * 1024 * 1024;
const allowedTypes = ["image/jpeg", "image/png", "image/webp"];

export function ScheduledImageCampaignForm({ busy, statusReady, statusChecked, sendEnabled, managementReady, schedule, onCreate, onStop, onError }: {
  busy: boolean;
  statusReady: boolean;
  statusChecked: boolean;
  sendEnabled: boolean;
  managementReady: boolean;
  schedule: { status: string; total: number; solicitados: number; ignorados: number; falhas: number; incertos: number; proximo_lote_em: string | null } | null;
  onCreate: (images: string[], originId: string, inicioEm: string | null, fimEm: string | null) => Promise<void>;
  onStop: () => Promise<void>;
  onError: (message: string) => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [inicioEm, setInicioEm] = useState("");
  const [fimEm, setFimEm] = useState("");
  const [previews, setPreviews] = useState<string[]>([]);
  const fileInput = useRef<HTMLInputElement>(null);
  const submitting = useRef(false);
  const originId = useRef(newOriginId());
  useEffect(() => {
    const urls = files.map((file) => URL.createObjectURL(file));
    setPreviews(urls);
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, [files]);
  async function submit() {
    if (!files.length || busy || !statusReady || submitting.current || schedule?.status === "ATIVO") return;
    if (inicioEm && fimEm && fimEm < inicioEm) { onError("A data final deve ser igual ou posterior à inicial."); return; }
    submitting.current = true;
    try {
      const images = await Promise.all(files.map((file) => new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
        reader.onerror = () => reject(new Error("Falha ao ler a imagem"));
        reader.readAsDataURL(file);
      })));
      await onCreate(images, originId.current, inicioEm || null, fimEm || null);
      setFiles([]);
      setInicioEm(""); setFimEm("");
      originId.current = newOriginId();
      if (fileInput.current) fileInput.current.value = "";
    } finally { submitting.current = false; }
  }
  return <section className="panel campaign-form-panel image-campaign-form" aria-label="Campanha automática com imagem">
    <h2>Envio automático de imagem da oferta</h2>
    <p className="muted">Anexe de uma a quatro fotos. Cada cliente receberá as fotos separadamente, na ordem anexada. A mesma oferta seguirá para três clientes autorizados por lote; após dois minutos, para outros três, até terminar a fila.</p>
    {!statusChecked && <p role="status">Consultando campanhas preparadas...</p>}
    {statusChecked && !statusReady && <p role="alert">Não foi possível consultar o andamento. Aguarde a reconexão antes de salvar outra imagem.</p>}
    {schedule?.status === "ATIVO" && <p role="status">Envio automático em andamento: {schedule.solicitados} solicitação(ões) de {schedule.total} contato(s); {schedule.ignorados} ignorado(s), {schedule.falhas} falha(s), {schedule.incertos} resultado(s) incerto(s).{schedule.proximo_lote_em ? ` Próximo lote a partir de ${new Date(schedule.proximo_lote_em).toLocaleString("pt-BR")}.` : ""}</p>}
    {schedule?.status === "ATIVO" && <button type="button" className="small-button" disabled={busy} onClick={() => void onStop().catch((error) => onError(error instanceof Error ? error.message : "Falha ao parar os lotes"))}>Parar próximos lotes</button>}
    {schedule?.status === "CONCLUIDO" && <p role="status">Último agendamento concluído: {schedule.solicitados} solicitação(ões) de {schedule.total} contato(s).</p>}
    {schedule?.status === "PARADO" && <p role="status">Último agendamento interrompido. Nenhum novo lote será iniciado.</p>}
    {!sendEnabled && <p role="status" className="muted">O envio real está desabilitado. A campanha pode ser criada, mas os lotes só sairão quando a homologação de envio for ativada.</p>}
    {managementReady && <div className="two-columns"><label>Data de início<input type="date" value={inicioEm} onChange={(event) => setInicioEm(event.target.value)} disabled={busy} /></label><label>Data de fim<input type="date" min={inicioEm || undefined} value={fimEm} onChange={(event) => setFimEm(event.target.value)} disabled={busy} /></label></div>}
    <label>Imagens da oferta (JPG, PNG ou WebP, até 3 MB cada)
      <input ref={fileInput} type="file" multiple accept="image/jpeg,image/png,image/webp" disabled={busy || !statusReady || schedule?.status === "ATIVO"} onChange={(event) => {
        const selected = Array.from(event.target.files ?? []);
        if (selected.length > 4 || selected.some((file) => !allowedTypes.includes(file.type) || file.size > maxBytes || !file.size)) {
          onError("Escolha de uma a quatro imagens JPG, PNG ou WebP de até 3 MB cada."); event.target.value = ""; setFiles([]); return;
        }
        if (selected.length) originId.current = newOriginId();
        setFiles(selected);
      }} />
    </label>
    {previews.map((url, index) => <div key={url}><strong>Foto {index + 1}</strong><img className="campaign-image-preview" src={url} alt={`Prévia da foto ${index + 1}`} /></div>)}
    <button type="button" className="primary" disabled={!files.length || busy || !statusReady || schedule?.status === "ATIVO"} onClick={() => void submit().catch((error) => onError(error instanceof Error ? error.message : "Falha ao salvar campanha"))}>{busy ? "Salvando..." : "Criar campanha e iniciar fila"}</button>
  </section>;
}
