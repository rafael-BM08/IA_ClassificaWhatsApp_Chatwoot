import type { Campanha, CampanhaItem, Cliente, Classificacao, Conversa, Destinatario, Mensagem, Oferta, Produto, SystemStatus } from "../types/api";

function csrf(): string | undefined { return document.cookie.split("; ").find((value) => value.startsWith("ccav_csrf="))?.split("=")[1]; }
async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const method = options.method ?? "GET"; const headers = new Headers(options.headers); headers.set("Accept", "application/json");
  if (method !== "GET") { headers.set("Content-Type", "application/json"); headers.set("X-CSRF-Token", csrf() ?? ""); }
  const response = await fetch(path, { ...options, headers, credentials: "include" });
  if (!response.ok) { const body = await response.json().catch(() => ({})); throw new Error(body.detail ?? `Erro HTTP ${response.status}`); }
  return response.json() as Promise<T>;
}
export const api = {
  login: (token: string) => request<{ status: string }>("/auth/login", { method: "POST", body: JSON.stringify({ token }) }),
  me: () => request<{ status: string }>("/auth/me"),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),
  clientes: () => request<Cliente[]>("/api/clientes"), criarCliente: (data: object) => request<Cliente>("/api/clientes", { method: "POST", body: JSON.stringify(data) }), atualizarCliente: (id: string, data: object) => request<Cliente>(`/api/clientes/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  produtos: () => request<Produto[]>("/api/produtos"), criarProduto: (data: object) => request<Produto>("/api/produtos", { method: "POST", body: JSON.stringify(data) }), atualizarProduto: (id: string, data: object) => request<Produto>(`/api/produtos/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  ofertas: () => request<Oferta[]>("/api/ofertas"), criarOferta: (data: object) => request<Oferta>("/api/ofertas", { method: "POST", body: JSON.stringify(data) }), atualizarOferta: (id: string, data: object) => request<Oferta>(`/api/ofertas/${id}`, { method: "PATCH", body: JSON.stringify(data) }),
  campanhas: () => request<Campanha[]>("/api/campanhas"), criarCampanha: (data: object) => request<Campanha>("/api/campanhas", { method: "POST", body: JSON.stringify(data) }), simularCampanha: (id: string) => request<{ status: string; destinatarios_simulados: number }>(`/api/campanhas/${id}/simular`, { method: "POST" }),
  adicionarItem: (campanhaId: string, produtoId: string, ofertaId?: string) => request(`/api/campanhas/${campanhaId}/itens`, { method: "POST", body: JSON.stringify({ produto_id: produtoId, oferta_id: ofertaId ?? null }) }),
  adicionarDestinatario: (campanhaId: string, clienteId: string) => request(`/api/campanhas/${campanhaId}/destinatarios`, { method: "POST", body: JSON.stringify({ cliente_id: clienteId }) }),
  conversas: (estado?: string) => request<Conversa[]>(`/api/conversas${estado ? `?estado=${estado}` : ""}`), mensagens: (id: string) => request<Mensagem[]>(`/api/conversas/${id}/mensagens`), assumir: (id: string) => request<Conversa>(`/api/conversas/${id}/assumir`, { method: "POST" }), finalizar: (id: string) => request<Conversa>(`/api/conversas/${id}/finalizar`, { method: "POST" }),
  responder: (id: string, content: string) => request<Mensagem>(`/api/conversas/${id}/mensagens`, { method: "POST", body: JSON.stringify({ origem_id: `hml-ui-${crypto.randomUUID()}`, direcao: "ENTRADA", conteudo: content }) }),
  mensagemOperador: (id: string, content: string) => request<Mensagem>(`/api/conversas/${id}/mensagens`, { method: "POST", body: JSON.stringify({ origem_id: `hml-op-${crypto.randomUUID()}`, direcao: "SAIDA", conteudo: content }) }),
  classificar: (id: string, mensagemId: string) => request<Classificacao>(`/api/conversas/${id}/classificar`, { method: "POST", body: JSON.stringify({ mensagem_id: mensagemId }) }),
  classificacoes: (id: string) => request<Classificacao[]>(`/api/conversas/${id}/classificacoes`),
  destinatarios: (id: string) => request<Destinatario[]>(`/api/campanhas/${id}/destinatarios`), detalhesCampanha: (id: string) => request<{ campanha: Campanha; itens: CampanhaItem[]; destinatarios: Destinatario[] }>(`/api/campanhas/${id}/detalhes`),
  status: () => request<SystemStatus>("/api/status"),
  desativarCliente: (id: string) => request<Cliente>(`/api/clientes/${id}/desativar`, { method: "PATCH" }),
  desativarProduto: (id: string) => request<Produto>(`/api/produtos/${id}/desativar`, { method: "PATCH" }),
};
