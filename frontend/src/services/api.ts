import type { Campanha, CampanhaItem, CampanhaPreview, Cliente, Classificacao, ClassificacaoPendente, ClassificacaoRevisao, ContextoComercial, Conversa, Destinatario, ForcaVendasSyncResult, HomologationCleanupPreview, HomologationCleanupResult, Mensagem, Oferta, OfertaMargem, PendenciaPromocional, Produto, SessionInfo, SystemStatus, Usuario } from "../types/api";
import { newOriginId } from "./ids";

const campaignScope = new URLSearchParams(window.location.search).get("embedded") === "campaigns";
function csrf(): string | undefined { const name = campaignScope ? "ccav_campaign_csrf=" : "ccav_csrf="; return document.cookie.split("; ").find((value) => value.startsWith(name))?.split("=")[1]; }
async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = options.method ?? "GET"; const headers = new Headers(options.headers); headers.set("Accept", "application/json");
  if (campaignScope) headers.set("X-CCAV-Session-Scope", "campaigns");
  if (method !== "GET") { headers.set("Content-Type", "application/json"); headers.set("X-CSRF-Token", csrf() ?? ""); }
  const response = await fetch(path, { ...options, headers, credentials: "include" });
  if (response.status === 401 && !path.endsWith("/login")) window.dispatchEvent(new Event("ccav:session-invalid"));
  if (!response.ok) { const body = await response.json().catch(() => ({})); const detail = body.detail; throw new Error(typeof detail === "string" ? detail : detail ? JSON.stringify(detail) : `Erro HTTP ${response.status}`); }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
export const api = {
  primeiroContato: (mensagem_id: string, reenvio_unico = false) => request<Mensagem>("/api/whatsapp/primeiro-contato", { method: "POST", body: JSON.stringify({ mensagem_id, confirmar: true, reenvio_unico }) }),
  whatsappConfiguracao: () => request<{ provedor: string; habilitado: boolean; envio_externo_habilitado: boolean; campanhas_reais: boolean; whatsapp_web_pronto: boolean; primeiro_contato_id: string | null; primeiro_contato_habilitado: boolean; primeiro_contato_motivo: string | null; destinatarios_autorizados: number; estado_conexao: string }>("/api/whatsapp/configuracao"),
  whatsappWebStatus: () => request<{ estado: string; qr?: string | null; connectedPhone?: string | null; erro?: string }>("/api/whatsapp/web-conexao"),
  whatsappWebAcao: (action: string) => request<{ estado: string; qr?: string | null; connectedPhone?: string | null; erro?: string }>(`/api/whatsapp/web-conexao/${action}`, { method: "POST" }),
  whatsappEnviar: (data: object) => request<Mensagem>("/api/whatsapp/enviar-texto", { method: "POST", body: JSON.stringify(data) }),
  criarAutorizacaoWhatsApp: (data: object) => request<{ id: string; expira_em: string }>("/api/whatsapp/autorizacoes", { method: "POST", body: JSON.stringify(data) }),
  conversasArquivadas: () => request<Conversa[]>("/api/conversas?arquivadas=true"),
  arquivarConversa: (id: string) => request<Conversa>(`/api/conversas/${id}/arquivar`, { method: "POST" }),
  resolverPendencia: (id: string, data: object) => request<{ id: string; status: string }>(`/api/pendencias-promocionais/${id}/resolver`, { method: "POST", body: JSON.stringify(data) }),
  login: (username: string, password: string) => request<{ status: string }>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  campaignsLogin: (username: string, password: string) => request<{ status: string }>("/auth/campaigns/login", { method: "POST", body: JSON.stringify({ username, password }) }),
  me: () => request<SessionInfo>("/auth/me"),
  campaignsMe: () => request<SessionInfo>("/auth/campaigns/me"),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),
  campaignsLogout: () => request<{ status: string }>("/auth/campaigns/logout", { method: "POST" }),
  trocarSenha: (senhaAtual: string, novaSenha: string) => request<{ status: string }>("/auth/trocar-senha", { method: "POST", body: JSON.stringify({ senha_atual: senhaAtual, nova_senha: novaSenha }) }),
  clientes: () => request<Cliente[]>("/api/clientes"), clientesCampanhas: () => request<Cliente[]>("/api/campanhas/clientes-disponiveis"), criarCliente: (data: object) => request<Cliente>("/api/clientes", { method: "POST", body: JSON.stringify(data) }), atualizarCliente: (id: string, data: object) => request<Cliente>(`/api/clientes/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  produtos: () => request<Produto[]>("/api/produtos"), produtosCampanha: () => request<Produto[]>("/api/produtos/campanha"), produtosAdmin: () => request<Produto[]>("/api/produtos/admin"), sincronizarForcaVendas: () => request<ForcaVendasSyncResult>("/api/integracoes/forca-vendas/sincronizar", { method: "POST" }), criarProduto: (data: object) => request<Produto>("/api/produtos", { method: "POST", body: JSON.stringify(data) }), atualizarProduto: (id: string, data: object) => request<Produto>(`/api/produtos/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  ofertas: () => request<Oferta[]>("/api/ofertas"), criarOferta: (data: object) => request<Oferta>("/api/ofertas", { method: "POST", body: JSON.stringify(data) }), calcularMargemOferta: (data: object) => request<OfertaMargem[]>("/api/ofertas/margem", { method: "POST", body: JSON.stringify(data) }), atualizarOferta: (id: string, data: object) => request<Oferta>(`/api/ofertas/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  campanhas: () => request<Campanha[]>("/api/campanhas"), criarCampanha: (data: object) => request<Campanha>("/api/campanhas", { method: "POST", body: JSON.stringify(data) }), previewCampanha: (data: object) => request<CampanhaPreview>("/api/campanhas/preview", { method: "POST", body: JSON.stringify(data) }), comporCampanha: (id: string, mensagemAbertura: string) => request<Campanha>(`/api/campanhas/${id}/compor`, { method: "POST", body: JSON.stringify({ mensagem_abertura: mensagemAbertura }) }), simularCampanha: (id: string) => request<{ status: string; destinatarios_simulados: number; destinatarios_ignorados?: number }>(`/api/campanhas/${id}/simular`, { method: "POST" }), enviarCampanha: (id: string) => request<{ enviados: string[]; ja_tentados: string[]; falhas: { cliente_id: string; motivo: string }[] }>(`/api/campanhas/${id}/enviar`, { method: "POST", body: JSON.stringify({ confirmar: true }) }),
  editarCampanha: (id: string, data: object) => request<Campanha>(`/api/campanhas/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  capacidadesCampanha: () => request<{ vigencia_e_arquivamento: boolean }>("/api/campanhas/capacidades"),
  excluirCampanha: (id: string) => request<void>(`/api/campanhas/${id}`, { method: "DELETE" }),
  criarCampanhaImagem: (data: { imagens_base64: string[]; destinatarios: string[]; inicio_em?: string | null; fim_em?: string | null }) => request<Campanha>("/api/campanhas/imagem", { method: "POST", body: JSON.stringify(data) }),
  criarCampanhaImagemAutomatica: (imagens_base64: string[], origem_id: string, inicio_em: string | null, fim_em: string | null) => request<{ campanha: Campanha; preparadas: number; agendamento_id: string | null; destinatarios_agendados: number }>("/api/campanhas/imagem-automatica", { method: "POST", body: JSON.stringify({ imagens_base64, origem_id, inicio_em, fim_em }) }),
  statusCampanhasImagemAutomatica: () => request<{ preparadas: number; agendamento: { id: string; status: string; total: number; solicitados: number; ignorados: number; falhas: number; incertos: number; proximo_lote_em: string | null } | null }>("/api/campanhas/imagem-automatica/status"),
  pararCampanhasImagemAutomatica: () => request<{ status: string }>("/api/campanhas/imagem-automatica/parar", { method: "POST" }),
  adicionarItem: (campanhaId: string, produtoId: string, ofertaId?: string) => request(`/api/campanhas/${campanhaId}/itens`, { method: "POST", body: JSON.stringify({ produto_id: produtoId, oferta_id: ofertaId ?? null }) }),
  adicionarDestinatario: (campanhaId: string, clienteId: string) => request(`/api/campanhas/${campanhaId}/destinatarios`, { method: "POST", body: JSON.stringify({ cliente_id: clienteId }) }),
  conversas: (estado?: string) => request<Conversa[]>(`/api/conversas${estado ? `?estado=${estado}` : ""}`), contextoComercial: (id: string) => request<ContextoComercial>(`/api/conversas/${id}/contexto-comercial`), mensagens: (id: string) => request<Mensagem[]>(`/api/conversas/${id}/mensagens`), assumir: (id: string) => request<Conversa>(`/api/conversas/${id}/assumir`, { method: "POST" }), finalizar: (id: string) => request<Conversa>(`/api/conversas/${id}/finalizar`, { method: "POST" }),
  responder: (id: string, content: string) => request<Mensagem>(`/api/conversas/${id}/mensagens`, { method: "POST", body: JSON.stringify({ origem_id: `hml-ui-${newOriginId()}`, direcao: "ENTRADA", conteudo: content }) }),
  mensagemOperador: (id: string, content: string) => request<Mensagem>(`/api/conversas/${id}/mensagens`, { method: "POST", body: JSON.stringify({ origem_id: `hml-op-${newOriginId()}`, direcao: "SAIDA", conteudo: content }) }),
  classificar: (id: string, mensagemId: string) => request<Classificacao>(`/api/conversas/${id}/classificar`, { method: "POST", body: JSON.stringify({ mensagem_id: mensagemId }) }),
  revisaoClassificacoes: () => request<ClassificacaoPendente[]>("/api/conversas/revisao"), pendenciasPromocionais: () => request<PendenciaPromocional[]>("/api/conversas/pendencias-promocionais"), revisarClassificacao: (conversaId: string, classificacaoId: string, data: object) => request<ClassificacaoRevisao>(`/api/conversas/${conversaId}/classificacoes/${classificacaoId}/revisar`, { method: "POST", body: JSON.stringify(data) }), encaminharHumano: (id: string, motivo: string) => request<Conversa>(`/api/conversas/${id}/encaminhar-humano`, { method: "POST", body: JSON.stringify({ motivo }) }),
  classificacoes: (id: string) => request<Classificacao[]>(`/api/conversas/${id}/classificacoes`),
  destinatarios: (id: string) => request<Destinatario[]>(`/api/campanhas/${id}/destinatarios`), detalhesCampanha: (id: string) => request<{ campanha: Campanha; itens: CampanhaItem[]; destinatarios: Destinatario[] }>(`/api/campanhas/${id}/detalhes`),
  campanhaImagens: (id: string) => request<{ total: number }>(`/api/campanhas/${id}/imagens`),
  status: () => request<SystemStatus>("/api/status"),
  usuarios: () => request<Usuario[]>("/api/usuarios"), criarUsuario: (data: object) => request<Usuario>("/api/usuarios", { method: "POST", body: JSON.stringify(data) }), atualizarStatusUsuario: (id: string, ativo: boolean) => request<Usuario>(`/api/usuarios/${id}/status`, { method: "PATCH", body: JSON.stringify({ ativo }) }), excluirUsuario: (id: string) => request<{ status: string }>(`/api/usuarios/${id}`, { method: "DELETE" }),
  desativarCliente: (id: string) => request<Cliente>(`/api/clientes/${id}/desativar`, { method: "PATCH" }), excluirCliente: (id: string) => request<{ status: string }>(`/api/clientes/${id}`, { method: "DELETE" }),
  desativarProduto: (id: string) => request<Produto>(`/api/produtos/${id}/desativar`, { method: "PATCH" }),
  limpezaHomologacaoPreview: () => request<HomologationCleanupPreview>("/api/admin/maintenance/homologation"),
  limparHomologacao: (confirmation: string, password: string) => request<HomologationCleanupResult>("/api/admin/maintenance/homologation", { method: "POST", body: JSON.stringify({ confirmation, password }) }),
};
