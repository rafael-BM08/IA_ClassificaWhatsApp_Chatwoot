import type { FormEvent } from "react";
import { Modal } from "../../../components/ui";
import type { Campanha } from "../../../types/api";

export type CampaignEditForm = { nome: string; descricao: string; mensagem: string; inicio_em: string; fim_em: string };

export function CampaignEditModal({ campaign, form, onChange, onSave, onClose, busy }: {
  campaign: Campanha;
  form: CampaignEditForm;
  onChange: (value: CampaignEditForm) => void;
  onSave: (event: FormEvent) => void;
  onClose: () => void;
  busy: boolean;
}) {
  return <Modal title={`Editar campanha: ${campaign.nome}`} onClose={onClose}>
    <form className="stack-form" onSubmit={onSave}>
      <label>Nome<input required maxLength={160} value={form.nome} onChange={(event) => onChange({ ...form, nome: event.target.value })} /></label>
      <label>Descrição<input maxLength={500} value={form.descricao} onChange={(event) => onChange({ ...form, descricao: event.target.value })} /></label>
      <div className="two-columns"><label>Data de início<input type="date" value={form.inicio_em} onChange={(event) => onChange({ ...form, inicio_em: event.target.value })} /></label><label>Data de fim<input type="date" min={form.inicio_em || undefined} value={form.fim_em} onChange={(event) => onChange({ ...form, fim_em: event.target.value })} /></label></div>
      {!campaign.envio_automatico && ["RASCUNHO", "AGUARDANDO_INICIO"].includes(campaign.status) ? <label>Mensagem<textarea value={form.mensagem} onChange={(event) => onChange({ ...form, mensagem: event.target.value })} /></label> : <p className="muted">O conteúdo enviado permanece preservado. Você pode alterar nome e datas.</p>}
      <div className="form-actions"><button type="button" className="ghost" disabled={busy} onClick={onClose}>Cancelar</button><button className="primary" disabled={busy}>{busy ? "Salvando..." : "Salvar alterações"}</button></div>
    </form>
  </Modal>;
}

export function CampaignDeleteModal({ campaign, busy, onDelete, onClose }: {
  campaign: Campanha;
  busy: boolean;
  onDelete: () => void;
  onClose: () => void;
}) {
  return <Modal title="Excluir campanha" onClose={onClose}>
    <p>Arquivar <strong>{campaign.nome}</strong>? Ela sairá da lista e os próximos envios serão interrompidos. O histórico dos contatos já processados será preservado.</p>
    <div className="form-actions"><button className="ghost" disabled={busy} onClick={onClose}>Cancelar</button><button className="primary" disabled={busy} onClick={onDelete}>{busy ? "Arquivando..." : "Confirmar exclusão"}</button></div>
  </Modal>;
}
