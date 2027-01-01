import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { Modal } from "../../../components/ui";
import { api } from "../../../services/api";
import type { ClassificacaoPendente } from "../../../types/api";

const categories = ["INTERESSADO", "SEM_INTERESSE", "SOLICITOU_HUMANO", "NAO_CONTATAR", "INDEFINIDO"];

export function ReviewQueue({ onError }: { onError: (message: string) => void }) {
  const [items, setItems] = useState<ClassificacaoPendente[]>([]);
  const [selected, setSelected] = useState<ClassificacaoPendente>();
  const [category, setCategory] = useState("INTERESSADO");
  const [reason, setReason] = useState("");
  const [forward, setForward] = useState(false);
  const [busy, setBusy] = useState(false);
  async function load() { try { setItems(await api.revisaoClassificacoes()); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao carregar revisões."); } }
  useEffect(() => { void load(); }, []);
  async function save(event: FormEvent) { event.preventDefault(); if (!selected || busy) return; setBusy(true); try { await api.revisarClassificacao(selected.conversa_id, selected.id, { categoria_corrigida: category, justificativa: reason || undefined, encaminhar_humano: forward }); setSelected(undefined); setReason(""); setForward(false); await load(); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao salvar revisão."); } finally { setBusy(false); } }
  if (!items.length) return null;
  return <><section className="panel review-queue"><div><strong>Revisões pendentes</strong><span>{items.length} classificação(ões) aguardando análise administrativa.</span></div><div className="review-list">{items.map((item) => <button type="button" className="review-item" key={item.id} onClick={() => { setSelected(item); setCategory(item.categoria === "INDEFINIDO" ? "INTERESSADO" : item.categoria); }}>{item.mensagem ?? "Mensagem não disponível"}<small>{item.categoria} · {new Date(item.created_at).toLocaleString("pt-BR")}</small></button>)}</div></section>{selected && <Modal title="Revisar classificação" onClose={() => { if (!busy) setSelected(undefined); }}><form onSubmit={save} className="stack-form"><p><strong>Mensagem do cliente</strong><br />{selected.mensagem ?? "Não disponível"}</p><p><strong>Classificação original:</strong> {selected.categoria}</p><label>Nova classificação<select value={category} onChange={(event) => setCategory(event.target.value)}>{categories.map((item) => <option value={item} key={item}>{item}</option>)}</select></label><label>Justificativa<textarea value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Explique a decisão administrativa." /></label><label className="checkbox-line"><input type="checkbox" checked={forward} onChange={(event) => setForward(event.target.checked)} /> Salvar e encaminhar ao vendedor</label><div className="form-actions"><button type="button" className="ghost" disabled={busy} onClick={() => setSelected(undefined)}>Cancelar</button><button className="primary" disabled={busy}>{busy ? "Salvando..." : "Salvar correção"}</button></div></form></Modal>}</>;
}
