export type ConversationState = "PROMOCAO_ENVIADA" | "AGUARDANDO_RESPOSTA" | "INTERESSE_DETECTADO" | "AGUARDANDO_HUMANO" | "ATENDIMENTO_HUMANO" | "FINALIZADO" | "NAO_CONTATAR";
export interface Cliente { id: string; nome: string; telefone_e164: string; autorizado_mensagens_teste: boolean; ativo: boolean; homologacao: boolean; bloqueado: boolean; }
export interface Produto { id: string; codigo: string; descricao: string; unidade_embalagem: string; preco_referencia: string; ativo: boolean; }
export interface Oferta { id: string; produto_id: string; preco_promocional: string; validade_inicio?: string; validade_fim?: string; descricao_comercial: string; status: string; created_at: string; updated_at: string; }
export interface Campanha { id: string; nome: string; descricao?: string; mensagem: string; status: string; created_at: string; }
export interface CampanhaItem { id: string; campanha_id: string; produto_id: string; oferta_id?: string; codigo_snapshot: string; descricao_snapshot: string; unidade_snapshot: string; preco_referencia_snapshot: string; preco_promocional_snapshot?: string; texto_snapshot: string; }
export interface Conversa { id: string; cliente_id: string; cliente_nome: string; cliente_telefone: string; estado: ConversationState; vendedor_id?: string; updated_at: string; ultima_mensagem?: string; ultima_mensagem_em?: string; }
export interface Mensagem { id: string; conversa_id: string; origem_id: string; direcao: "ENTRADA" | "SAIDA"; conteudo: string; modo?: string; status_envio?: string; created_at: string; }
export interface Classificacao { id: string; conversa_id: string; mensagem_id?: string; categoria: string; requer_revisao: boolean; created_at: string; }
export interface Destinatario { id: string; cliente_id: string; status_simulacao: string; simulacao_realizada_em?: string; }
export interface SystemStatus { ollama: string; homologacao: boolean; modelo: string; }
