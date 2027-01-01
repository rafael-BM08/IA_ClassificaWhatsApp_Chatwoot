import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { EmptyState, Modal, PageHeader } from "../../components/ui";
import { api } from "../../services/api";
import type { Campanha, CampanhaItem, Cliente, Destinatario, Oferta, OfertaMargem, Produto } from "../../types/api";
import { CampaignHistory } from "./components/CampaignHistory";
import { CampaignDeleteModal, CampaignEditModal } from "./components/CampaignManagementModals";
import { CampaignPreview } from "./components/CampaignPreview";
import { ImageCampaignForm } from "./components/ImageCampaignForm";
import { ScheduledImageCampaignForm } from "./components/ScheduledImageCampaignForm";
import { SelectedProducts, type SelectedCampaignItem } from "./components/SelectedProducts";
import { ImageCampaignFlowError, runImageCampaign } from "./imageCampaignFlow";

type CampaignForm = { nome: string; descricao: string; mensagem: string; inicio_em: string; fim_em: string; produto_id: string; oferta_id: string; cliente_id: string };
const emptyForm: CampaignForm = { nome: "", descricao: "", mensagem: "", inicio_em: "", fim_em: "", produto_id: "", oferta_id: "", cliente_id: "" };
function brl(value: string | number | null) { return value == null ? "preço de venda pendente" : new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(Number(value)); }
function date(value?: string) { return value ? new Date(value).toLocaleDateString("pt-BR") : "—"; }
function validity(start?: string, end?: string) {
  if (!start && !end) return "Sem validade definida";
  if (start && end) return `${date(start)} a ${date(end)}`;
  return start ? `A partir de ${date(start)}` : `Até ${date(end)}`;
}
const deliveryLabels: Record<string, string> = { SOLICITADO: "Envio solicitado", ACEITO_API: "Aceito pelo WhatsApp, aguardando confirmação de entrega", ENVIADO: "Enviado, aguardando entrega", ENTREGUE: "Entregue", LIDO: "Lido", FALHA: "Falha no envio", INCERTO: "Resultado incerto" };
const imageScope = new URLSearchParams(window.location.search).get("embedded") === "campaigns" ? "?scope=campaigns" : "";

function outboundPreview(message: string) {
  return message.replace(/\n*Simulação de homologação\s*[—–-]\s*envio real desabilitado\.\s*$/i, "").trimEnd();
}

export function CampanhasPage({ onError, role = "ADMINISTRADOR" }: { onError: (message: string) => void; role?: "ADMINISTRADOR" | "VENDEDOR" }) {
  const [mode, setMode] = useState<"SIMULACAO" | "REAL">(role === "VENDEDOR" ? "SIMULACAO" : "REAL");
  const [sendEnabled, setSendEnabled] = useState(false);
  const [campaignKind, setCampaignKind] = useState<"TEXT" | "IMAGE">("TEXT");
  const [imageMode, setImageMode] = useState<"AUTOMATICO" | "TESTE">("AUTOMATICO");
  const [imageSaving, setImageSaving] = useState(false);
  const [automaticStatus, setAutomaticStatus] = useState<Awaited<ReturnType<typeof api.statusCampanhasImagemAutomatica>>>({ preparadas: 0, agendamento: null });
  const [automaticStatusReady, setAutomaticStatusReady] = useState(false);
  const [automaticStatusChecked, setAutomaticStatusChecked] = useState(false);
  const [dispatchNotice, setDispatchNotice] = useState("");
  const [processing, setProcessing] = useState(false);
  const [managementReady, setManagementReady] = useState(false);
  const [editing, setEditing] = useState<Campanha>();
  const [editForm, setEditForm] = useState({ nome: "", descricao: "", mensagem: "", inicio_em: "", fim_em: "" });
  const [deleting, setDeleting] = useState<Campanha>();
  const [savingChange, setSavingChange] = useState(false);
  const [items, setItems] = useState<Campanha[]>([]); const [clients, setClients] = useState<Cliente[]>([]); const [products, setProducts] = useState<Produto[]>([]); const [offers, setOffers] = useState<Oferta[]>([]); const [selectedItems, setSelectedItems] = useState<SelectedCampaignItem[]>([]); const [selectedClients, setSelectedClients] = useState<string[]>([]); const [form, setForm] = useState<CampaignForm>(emptyForm); const [recipientSearch, setRecipientSearch] = useState(""); const [previewText, setPreviewText] = useState(""); const [previewLoading, setPreviewLoading] = useState(false); const [previewOpen, setPreviewOpen] = useState(false); const [confirm, setConfirm] = useState<Campanha>(); const [detail, setDetail] = useState<{ campanha: Campanha; itens: CampanhaItem[]; destinatarios: Destinatario[]; image_count: number }>(); const [offerPrice, setOfferPrice] = useState(""); const [offerDescription, setOfferDescription] = useState(""); const [marginPreview, setMarginPreview] = useState<OfertaMargem[]>(); const [marginLoading, setMarginLoading] = useState(false); const [offerSaving, setOfferSaving] = useState(false);
  const load = async () => { try { const [campaigns, customerList, productList, offerList] = await Promise.all([api.campanhas(), role === "VENDEDOR" ? api.clientesCampanhas() : api.clientes(), api.produtosCampanha(), api.ofertas()]); setItems(campaigns); setClients(customerList); setProducts(productList.filter((product) => Number(product.estoque_disponivel) > 0)); setOffers(offerList); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao carregar campanhas"); } };
  useEffect(() => { void load(); }, []);
  useEffect(() => { void api.capacidadesCampanha().then((value) => setManagementReady(value.vigencia_e_arquivamento)).catch(() => setManagementReady(false)); }, []);
  useEffect(() => { void api.whatsappConfiguracao().then((configuration) => setSendEnabled(configuration.campanhas_reais)).catch(() => setSendEnabled(false)); }, []);
  useEffect(() => {
    if (role !== "VENDEDOR") return;
    const refresh = () => { void api.statusCampanhasImagemAutomatica()
      .then((value) => { setAutomaticStatus(value); setAutomaticStatusReady(true); setAutomaticStatusChecked(true); })
      .catch(() => { setAutomaticStatusReady(false); setAutomaticStatusChecked(true); }); };
    refresh();
    const timer = window.setInterval(refresh, 5000);
    return () => window.clearInterval(timer);
  }, [role]);
  async function composePreview(openModal = false) { if (!form.mensagem.trim() || !selectedItems.length) { setPreviewText(""); if (openModal) onError("Informe o texto de abertura e selecione pelo menos um produto."); return; } setPreviewLoading(true); try { const response = await api.previewCampanha({ mensagem_abertura: form.mensagem, itens: selectedItems.map((item) => ({ produto_id: item.productId, oferta_id: item.offerId ?? null })) }); setPreviewText(response.mensagem); if (openModal) setPreviewOpen(true); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao gerar prévia da campanha"); } finally { setPreviewLoading(false); } }
  useEffect(() => { const timer = window.setTimeout(() => { void composePreview(); }, 350); return () => window.clearTimeout(timer); }, [form.mensagem, selectedItems]);
  function addProduct() { const product = products.find((item) => item.id === form.produto_id); if (product?.preco_referencia == null && !form.oferta_id) { onError("Este produto não tem preço de referência; crie uma oferta antes de adicioná-lo à campanha."); return; } if (form.produto_id && !selectedItems.some((item) => item.productId === form.produto_id)) setSelectedItems([...selectedItems, { productId: form.produto_id, offerId: form.oferta_id || undefined }]); setForm({ ...form, produto_id: "", oferta_id: "" }); }
  useEffect(() => {
    if (!form.produto_id || !offerPrice) { setMarginPreview(undefined); setMarginLoading(false); return; }
    let active = true;
    const timer = window.setTimeout(() => {
      setMarginLoading(true);
      void api.calcularMargemOferta({ produto_id: form.produto_id, preco_promocional: offerPrice })
        .then((margins) => { if (active) setMarginPreview(margins); })
        .catch((error) => { if (active) { setMarginPreview(undefined); onError(error instanceof Error ? error.message : "Falha ao calcular margem"); } })
        .finally(() => { if (active) setMarginLoading(false); });
    }, 250);
    return () => { active = false; window.clearTimeout(timer); };
  }, [form.produto_id, offerPrice]);
  async function createOfferForCampaign() {
    if (!form.produto_id) { onError("Selecione um produto antes de criar a oferta."); return; }
    if (!offerPrice || !offerDescription.trim()) { onError("Informe o preço e a descrição comercial da oferta."); return; }
    if (marginLoading || !marginPreview?.length || marginPreview.some((margin) => !margin.aprovada)) { onError("O preço da oferta precisa cumprir o mínimo em todas as filiais com estoque."); return; }
    setOfferSaving(true);
    try {
      const created = await api.criarOferta({ produto_id: form.produto_id, preco_promocional: offerPrice, descricao_comercial: offerDescription.trim() });
      setOffers((current) => [created, ...current]);
      setMarginPreview(created.margens_por_filial ?? []);
      setSelectedItems((current) => [...current.filter((item) => item.productId !== created.produto_id), { productId: created.produto_id, offerId: created.id }]);
      setOfferPrice(""); setOfferDescription(""); setForm({ ...form, produto_id: "", oferta_id: "" });
    } catch (error) { onError(error instanceof Error ? error.message : "Falha ao criar oferta"); }
    finally { setOfferSaving(false); }
  }
  function addClient() { if (form.cliente_id && !selectedClients.includes(form.cliente_id)) setSelectedClients([...selectedClients, form.cliente_id]); setForm({ ...form, cliente_id: "" }); }
  async function submit(event: FormEvent) { event.preventDefault(); if (!form.nome.trim() || !form.mensagem.trim() || !selectedItems.length || !selectedClients.length) { onError("Preencha nome, abertura, itens e destinatários autorizados."); return; } await composePreview(true); }
  async function createCampaign() { try { const campaign = await api.criarCampanha({ nome: form.nome, descricao: form.descricao || undefined, mensagem: form.mensagem, inicio_em: form.inicio_em || null, fim_em: form.fim_em || null }); for (const item of selectedItems) await api.adicionarItem(campaign.id, item.productId, item.offerId); for (const clientId of selectedClients) await api.adicionarDestinatario(campaign.id, clientId); const composed = await api.comporCampanha(campaign.id, form.mensagem); setPreviewOpen(false); setConfirm(composed); setSelectedItems([]); setSelectedClients([]); setForm(emptyForm); setPreviewText(""); await load(); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao criar campanha. Verifique se houve criação parcial antes de tentar novamente."); } }
  async function createImageCampaign(images: string[], recipients: string[], inicioEm: string | null, fimEm: string | null) {
    if (!sendEnabled) throw new Error("O envio real está desabilitado. Ative a homologação antes de criar a campanha com imagem.");
    setImageSaving(true);
    setDispatchNotice("");
    try {
      if (inicioEm && inicioEm > new Date().toLocaleDateString("sv-SE")) {
        const campaign = await api.criarCampanhaImagem({ imagens_base64: images, destinatarios: recipients, inicio_em: inicioEm, fim_em: fimEm });
        setDispatchNotice("Campanha salva para data futura. Ela não será enviada automaticamente; inicie o envio pelo histórico a partir da data de início.");
        await load();
        await showDetails(campaign.id);
        return;
      }
      const { campaignId, dispatch } = await runImageCampaign({ create: (data) => api.criarCampanhaImagem({ ...data, inicio_em: inicioEm, fim_em: fimEm }), simulate: api.simularCampanha, send: api.enviarCampanha }, images, recipients);
      const failures = dispatch.falhas.map(({ cliente_id, motivo }) =>
        `${clients.find((client) => client.id === cliente_id)?.nome ?? "Destinatário"}: ${motivo}`
      );
      setDispatchNotice([`Campanha criada. ${dispatch.enviados.length} envio(s) solicitado(s) ao WhatsApp. ${dispatch.ja_tentados.length} tentativa(s) já registrada(s).`, ...failures].join(" "));
      await load();
      await showDetails(campaignId);
    } catch (error) {
      if (error instanceof ImageCampaignFlowError) {
        await load();
        setDispatchNotice(`Rascunho ${error.campaignId} criado, mas o envio não foi concluído. Consulte o histórico antes de tentar novamente. ${error.message}`);
        return;
      }
      throw error;
    } finally { setImageSaving(false); }
  }
  async function createAutomaticImageCampaign(images: string[], originId: string, inicioEm: string | null, fimEm: string | null) {
    setImageSaving(true);
    try {
      const result = await api.criarCampanhaImagemAutomatica(images, originId, inicioEm, fimEm);
      setDispatchNotice(result.agendamento_id
        ? result.destinatarios_agendados === 0
          ? "Campanha criada, mas não há clientes autorizados e elegíveis. Nenhuma mensagem será enviada."
          : `Campanha criada. Fila iniciada para ${result.destinatarios_agendados} contato(s) autorizado(s), em lotes de 3 a cada 2 minutos.${sendEnabled ? "" : " O envio aguarda a habilitação da homologação."}`
        : "Campanha salva. Nenhuma mensagem foi enviada ainda.");
      await load();
      try { setAutomaticStatus(await api.statusCampanhasImagemAutomatica()); setAutomaticStatusReady(true); setAutomaticStatusChecked(true); }
      catch { setAutomaticStatusReady(false); setAutomaticStatusChecked(true); onError("Campanha salva, mas não foi possível atualizar o andamento. Consulte o histórico."); }
    } finally { setImageSaving(false); }
  }
  async function stopAutomaticImageCampaign() {
    setImageSaving(true);
    try {
      await api.pararCampanhasImagemAutomatica();
      setDispatchNotice("Próximos lotes interrompidos. Uma tentativa já iniciada pode concluir; confira o histórico.");
      setAutomaticStatus(await api.statusCampanhasImagemAutomatica());
      await load();
    } finally { setImageSaving(false); }
  }
  async function prepareSimulation(campaign: Campanha) { try { setConfirm(campaign.status === "SIMULADA" ? campaign : await api.comporCampanha(campaign.id, campaign.mensagem)); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao preparar a mensagem da campanha"); } }
  async function simulate(campaign: Campanha) {
    if (processing) return;
    setProcessing(true);
    setDispatchNotice("");
    try {
      if (campaign.status !== "SIMULADA") {
        const result = await api.simularCampanha(campaign.id);
        if (!result.destinatarios_simulados) throw new Error("A simulação não encontrou destinatários elegíveis.");
        if (result.destinatarios_ignorados) throw new Error(`${result.destinatarios_ignorados} destinatário(s) foram ignorados. Revise a campanha antes de enviar.`);
        if (!sendEnabled) setDispatchNotice(`${result.destinatarios_simulados} destinatário(s) simulados. Nenhuma mensagem real foi enviada.`);
      }
      if (sendEnabled) {
        const dispatch = await api.enviarCampanha(campaign.id);
        const failures = (dispatch.falhas ?? []).map(({ cliente_id, motivo }) =>
          `${clients.find((client) => client.id === cliente_id)?.nome ?? "Destinatário"}: ${motivo}`
        );
        setDispatchNotice([`${dispatch.enviados.length} envio(s) solicitado(s). ${dispatch.ja_tentados.length} tentativa(s) já registrada(s).`, ...failures].join(" "));
      }
      setConfirm(undefined);
    } catch (error) {
      setConfirm(undefined);
      onError(error instanceof Error ? error.message : "Falha ao processar campanha");
    } finally {
      await load();
      setProcessing(false);
    }
  }
  async function showDetails(id: string) { try { const result = await api.detalhesCampanha(id); const images = result.campanha.imagem_mime ? await api.campanhaImagens(id) : { total: 0 }; setDetail({ ...result, image_count: images.total }); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao consultar resultado"); } }
  function openEdit(campaign: Campanha) {
    setEditing(campaign);
    setEditForm({ nome: campaign.nome, descricao: campaign.descricao ?? "", mensagem: campaign.mensagem, inicio_em: campaign.inicio_em ?? "", fim_em: campaign.fim_em ?? "" });
  }
  async function saveEdit(event: FormEvent) {
    event.preventDefault();
    if (!editing || savingChange) return;
    if (editForm.inicio_em && editForm.fim_em && editForm.fim_em < editForm.inicio_em) { onError("A data final deve ser igual ou posterior à inicial."); return; }
    setSavingChange(true);
    try {
      await api.editarCampanha(editing.id, { nome: editForm.nome, descricao: editForm.descricao || null, mensagem: editForm.mensagem, inicio_em: editForm.inicio_em || null, fim_em: editForm.fim_em || null });
      setEditing(undefined); await load();
    } catch (error) { onError(error instanceof Error ? error.message : "Falha ao editar campanha"); }
    finally { setSavingChange(false); }
  }
  async function archiveSelected() {
    if (!deleting || savingChange) return;
    setSavingChange(true);
    try { await api.excluirCampanha(deleting.id); setDeleting(undefined); setDispatchNotice("Campanha arquivada. Os próximos envios foram interrompidos; o histórico permanece preservado."); await load(); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha ao arquivar campanha"); }
    finally { setSavingChange(false); }
  }
  const visibleInMode = (client: Cliente) => role === "VENDEDOR" || mode === "REAL" || (!client.autorizado_mensagens_teste && (client.elegivel_para_simulacao || client.motivo_bloqueio_simulacao === "Autorização para mensagens de homologação não marcada."));
  const eligibleForMode = (client: Cliente) => client.elegivel_para_simulacao && ((role === "VENDEDOR" || mode === "REAL") ? client.autorizado_mensagens_teste : true);
  const recipientBlockReason = (client: Cliente) => client.autorizado_mensagens_teste ? (client.motivo_bloqueio_simulacao ?? "revise o cadastro") : "Sem autorização de homologação";
  const filteredClients = clients.filter((item) => visibleInMode(item) && (!recipientSearch.trim() || `${item.nome} ${item.telefone_e164}`.toLowerCase().includes(recipientSearch.toLowerCase())));
  const recipientEmptyMessage = recipientSearch.trim()
    ? "Nenhum cliente corresponde à busca. Confira o nome ou telefone informado."
    : role === "VENDEDOR"
      ? "Nenhum cliente de homologação com autorização explícita está disponível para seleção."
    : mode === "REAL"
      ? clients.length === 0
        ? "Nenhum cliente cadastrado. Sincronize os clientes em Clientes."
        : "Nenhum cliente disponível na lista carregada."
      : "Nenhum cliente sem autorização de teste encontrado para simulação.";
  function changeMode(next: "SIMULACAO" | "REAL") { setMode(next); setSelectedClients([]); setRecipientSearch(""); }
  const lowestMargin = marginPreview?.length ? marginPreview.reduce((lowest, current) => Number(current.margem_percentual) < Number(lowest.margem_percentual) ? current : lowest) : undefined;
  return <>{dispatchNotice && <p role="status" className="panel">{dispatchNotice}</p>}<PageHeader title="Campanhas" subtitle="Configure, revise e simule comunicações promocionais com dados históricos preservados." /><div className="campaign-kind-switch" role="group" aria-label="Tipo de campanha"><button type="button" className={campaignKind === "TEXT" ? "active" : ""} aria-pressed={campaignKind === "TEXT"} onClick={() => setCampaignKind("TEXT")}>Produtos e texto</button><button type="button" className={campaignKind === "IMAGE" ? "active" : ""} aria-pressed={campaignKind === "IMAGE"} onClick={() => setCampaignKind("IMAGE")}>Imagem da oferta</button></div>{campaignKind === "IMAGE" && role === "VENDEDOR" && <div className="campaign-kind-switch" role="group" aria-label="Modo de envio de imagem"><button type="button" className={imageMode === "AUTOMATICO" ? "active" : ""} aria-pressed={imageMode === "AUTOMATICO"} onClick={() => setImageMode("AUTOMATICO")}>Envio automático</button><button type="button" className={imageMode === "TESTE" ? "active" : ""} aria-pressed={imageMode === "TESTE"} onClick={() => setImageMode("TESTE")}>Teste com contatos escolhidos</button></div>}<div className="campaign-workspace">{campaignKind === "IMAGE" ? role === "VENDEDOR" && imageMode === "AUTOMATICO" ? <ScheduledImageCampaignForm busy={imageSaving} statusReady={automaticStatusReady} statusChecked={automaticStatusChecked} sendEnabled={sendEnabled} managementReady={managementReady} schedule={automaticStatus.agendamento} onCreate={createAutomaticImageCampaign} onStop={stopAutomaticImageCampaign} onError={onError} /> : <ImageCampaignForm clients={clients} busy={imageSaving} sendEnabled={sendEnabled} managementReady={managementReady} onCreate={createImageCampaign} onError={onError} /> : <section className="panel campaign-form-panel"><form onSubmit={submit} className="stack-form"><div className="step-label">1 · Identificação</div><div className="two-columns"><label>Nome da campanha<input value={form.nome} onChange={(event) => setForm({ ...form, nome: event.target.value })} required /></label><label>Objetivo ou descrição<input value={form.descricao} onChange={(event) => setForm({ ...form, descricao: event.target.value })} /></label></div>{managementReady && <div className="two-columns"><label>Data de início<input type="date" value={form.inicio_em} onChange={(event) => setForm({ ...form, inicio_em: event.target.value })} /></label><label>Data de fim<input type="date" min={form.inicio_em || undefined} value={form.fim_em} onChange={(event) => setForm({ ...form, fim_em: event.target.value })} /></label></div>}<div className="step-label">2 · Produtos e ofertas</div><div className="offer-selection-grid"><label>Produto<select value={form.produto_id} onChange={(event) => { setMarginPreview(undefined); setForm({ ...form, produto_id: event.target.value, oferta_id: "" }); }}><option value="">Selecionar produto com estoque</option>{products.filter((item) => item.ativo).map((item) => <option value={item.id} key={item.id}>{item.codigo} · {item.descricao}</option>)}</select></label><label>Oferta existente<select value={form.oferta_id} onChange={(event) => setForm({ ...form, oferta_id: event.target.value })} disabled={!form.produto_id}><option value="">Sem oferta</option>{offers.filter((item) => item.produto_id === form.produto_id && item.status === "ATIVA").map((item) => <option value={item.id} key={item.id}>{item.descricao_comercial} · {brl(item.preco_promocional)} · até {date(item.validade_fim)}</option>)}</select></label><button type="button" className="small-button" disabled={!form.produto_id} onClick={addProduct}>Adicionar produto</button></div>
<section className="offer-creator" aria-label="Criar oferta"><div><h3>Criar nova oferta</h3><p>Informe o preço promocional e veja a margem antes de adicionar à campanha.</p></div><div className="offer-creator-grid"><label>Preço da oferta<input type="number" min="0" step="0.01" value={offerPrice} onChange={(event) => { setOfferPrice(event.target.value); setMarginPreview(undefined); }} disabled={!form.produto_id || offerSaving} /></label><label>Descrição comercial<input value={offerDescription} onChange={(event) => setOfferDescription(event.target.value)} placeholder="Ex.: Oferta especial da campanha" disabled={!form.produto_id || offerSaving} /></label></div><div className="offer-creator-actions"><span className={`offer-margin-state${marginPreview?.some((margin) => !margin.aprovada) ? " offer-margin-error" : ""}`} role="status">{marginLoading ? "Calculando margem..." : marginPreview?.some((margin) => !margin.aprovada) ? "Preço abaixo do limite permitido" : marginPreview?.length ? "Margem atualizada para o preço informado" : "Selecione produto e preço para calcular"}</span><button type="button" className="primary" disabled={!form.produto_id || !marginPreview?.length || marginPreview.some((margin) => !margin.aprovada) || marginLoading || offerSaving} onClick={() => void createOfferForCampaign()}>{offerSaving ? "Criando oferta..." : "Criar oferta e adicionar à campanha"}</button></div>{marginPreview && <p className={`offer-margin${marginPreview.some((margin) => !margin.aprovada) ? " offer-margin-error" : ""}`} role="status" aria-live="polite">{marginPreview.length ? <>Margem apresentada (menor valor): {Number(lowestMargin?.margem_percentual).toLocaleString("pt-BR", { maximumFractionDigits: 2 })}% · {lowestMargin?.regra} · {marginPreview.every((margin) => margin.aprovada) ? "Liberada" : "Abaixo do mínimo"}</> : "Margem indisponível: não há custo de estoque registrado para este produto."}</p>}{!marginPreview && <p className="muted offer-hint">A margem apresentada é calculada automaticamente por filial; o custo unitário não é exibido.</p>}</section><SelectedProducts items={selectedItems} products={products} offers={offers} onRemove={(productId) => setSelectedItems(selectedItems.filter((item) => item.productId !== productId))} /><div className="step-label">{role === "VENDEDOR" || mode === "REAL" ? "3 · Destinatários autorizados para homologação" : "3 · Destinatários sem autorização (simulação interna)"}</div><label>Pesquisar cliente ou telefone<input value={recipientSearch} onChange={(event) => setRecipientSearch(event.target.value)} placeholder="Buscar na lista de homologação" /></label><div className="recipient-picker">{filteredClients.length === 0 ? <EmptyState message={recipientEmptyMessage} /> : filteredClients.map((client) => <label className={`recipient-option${eligibleForMode(client) ? "" : " recipient-option-disabled"}`} key={client.id}><input type="checkbox" disabled={!eligibleForMode(client) || (selectedClients.length >= 4 && !selectedClients.includes(client.id))} checked={selectedClients.includes(client.id)} onChange={() => setSelectedClients(selectedClients.includes(client.id) ? selectedClients.filter((id) => id !== client.id) : selectedClients.length < 4 ? [...selectedClients, client.id] : selectedClients)} /><span><strong>{client.nome}</strong><small>{role === "VENDEDOR" ? (eligibleForMode(client) ? "Autorização de homologação confirmada" : `Bloqueado: ${recipientBlockReason(client)}`) : mode === "REAL" ? (eligibleForMode(client) ? "Autorizado para envio" : `Bloqueado: ${recipientBlockReason(client)}`) : "Sem autorização - somente simulação interna"}</small></span></label>)}</div><p className="selection-count">{selectedClients.length} de 4 destinatário(s) selecionado(s)</p><div className="step-label">4 · Introdução comercial</div><label>Texto de abertura<textarea value={form.mensagem} onChange={(event) => setForm({ ...form, mensagem: event.target.value })} placeholder="Ex.: Confira as ofertas selecionadas para sua empresa." required /></label><div className="form-actions"><button type="button" className="small-button" disabled={previewLoading} onClick={() => void composePreview(true)}>{previewLoading ? "Compondo..." : "Revisar campanha"}</button><button className="primary">Revisar e criar rascunho</button></div></form></section>}{campaignKind === "IMAGE" ? <aside className="campaign-preview-panel"><span className="header-kicker">Prévia comercial</span><h2>Imagem promocional</h2><p className="muted">Revise as fotos antes de salvar. Para vendedores, a campanha inicia a fila automática.</p><p className="preview-footnote">Cada contato autorizado é revalidado antes da tentativa de envio.</p></aside> : <CampaignPreview message={sendEnabled ? outboundPreview(previewText) : previewText} itemCount={selectedItems.length} recipientCount={selectedClients.length} loading={previewLoading} mode={sendEnabled ? "REAL" : mode} onModeChange={changeMode} allowModeChange={role === "ADMINISTRADOR"} />}</div><section className="campaign-history-section"><div className="section-heading"><div><h2>Histórico de campanhas</h2><p>{role === "VENDEDOR" ? "Você vê somente campanhas que criou." : "Contagens carregadas do backend, preservadas após atualizar a página."}</p></div></div><CampaignHistory sendEnabled={sendEnabled} items={items} onDetails={(id) => void showDetails(id)} onSimulate={(campaign) => void prepareSimulation(campaign)} managementReady={managementReady} onEdit={openEdit} onDelete={setDeleting} /></section>{editing && <CampaignEditModal campaign={editing} form={editForm} onChange={setEditForm} onSave={(event) => void saveEdit(event)} onClose={() => setEditing(undefined)} busy={savingChange} />}{deleting && <CampaignDeleteModal campaign={deleting} busy={savingChange} onDelete={() => void archiveSelected()} onClose={() => setDeleting(undefined)} />}{previewOpen && <Modal title="Revisão da campanha" onClose={() => setPreviewOpen(false)}><p><strong>{form.nome || "Campanha sem nome"}</strong></p><p className="muted">{selectedItems.length} produto(s) · {selectedClients.length} destinatário(s)</p><div className="preview-box campaign-preview"><p>{previewText}</p></div><div className="form-actions"><button className="ghost" onClick={() => setPreviewOpen(false)}>Voltar</button><button className="primary" disabled={previewLoading} onClick={() => void createCampaign()}>{previewLoading ? "Criando..." : "Criar rascunho"}</button></div></Modal>}{confirm && <Modal title={sendEnabled ? "Confirmar envio" : "Confirmar simulação"} onClose={() => { if (!processing) setConfirm(undefined); }}><p>{sendEnabled ? "Após confirmar, a Central enviará a oferta individualmente aos contatos autorizados selecionados. Cada resultado ficará registrado." : "Esta campanha será simulada somente para contatos autorizados. Nenhuma mensagem real será enviada."}</p><div className="preview-box campaign-preview">{confirm.imagem_mime ? <img className="campaign-image-preview" src={`/api/campanhas/${confirm.id}/imagem${imageScope}`} alt="Imagem da oferta" /> : <p>{sendEnabled ? outboundPreview(confirm.mensagem) : confirm.mensagem}</p>}</div><div className="form-actions"><button className="ghost" disabled={processing} onClick={() => setConfirm(undefined)}>Voltar</button><button className="primary" disabled={processing} onClick={() => void simulate(confirm)}>{processing ? "Processando..." : sendEnabled ? "Confirmar e enviar" : "Confirmar simulação"}</button></div></Modal>}{detail && <Modal title={`Resultado: ${detail.campanha.nome}`} onClose={() => setDetail(undefined)}><p className="muted">{detail.campanha.status} · criada em {new Date(detail.campanha.created_at).toLocaleString("pt-BR")}</p><div className="preview-box campaign-preview">{detail.campanha.imagem_mime ? Array.from({ length: detail.image_count }, (_, index) => <img key={index} className="campaign-image-preview" src={`/api/campanhas/${detail.campanha.id}/imagens/${index}${imageScope}`} alt={`Foto ${index + 1} da oferta`} />) : <p>{detail.campanha.mensagem}</p>}</div><h3>Produtos e snapshots</h3><ul className="campaign-detail-list">{detail.itens.map((item) => <li key={item.id}><strong>{item.codigo_snapshot} · {item.descricao_snapshot}</strong><span>{item.unidade_snapshot} · referência: {brl(item.preco_referencia_snapshot)} · promocional: {item.preco_promocional_snapshot == null ? "sem oferta" : brl(item.preco_promocional_snapshot)}</span><span>{item.texto_snapshot} · validade: {validity(item.validade_inicio_snapshot, item.validade_fim_snapshot)}</span></li>)}</ul><h3>Destinatários e resultado da simulação</h3><ul className="campaign-detail-list">{detail.destinatarios.map((recipient) => <li key={recipient.id}><strong>{clients.find((client) => client.id === recipient.cliente_id)?.nome ?? recipient.cliente_id}</strong><span>{recipient.status_simulacao} · {recipient.simulacao_realizada_em ? new Date(recipient.simulacao_realizada_em).toLocaleString("pt-BR") : "Ainda não simulada"} · {recipient.status_envio ? (deliveryLabels[recipient.status_envio] ?? recipient.status_envio) : "Sem tentativa de envio real"}</span></li>)}</ul></Modal>}</>;
}
