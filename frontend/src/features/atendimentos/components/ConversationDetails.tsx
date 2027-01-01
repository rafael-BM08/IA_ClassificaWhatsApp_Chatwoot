import { Badge } from "../../../components/ui";
import type { Classificacao, ContextoComercial, Conversa } from "../../../types/api";

function initials(value: string) { return value.split(" ").map((part) => part[0]).slice(0, 2).join("").toUpperCase(); }
function formatPhone(value: string) { return value.startsWith("+55") ? `(${value.slice(3, 5)}) ${value.slice(5, 10)}-${value.slice(10)}` : value; }

export function ConversationDetails({ selected, classifications, commercialContext }: { selected?: Conversa; classifications: Classificacao[]; commercialContext?: ContextoComercial }) {
  if (!selected) return <p className="context-muted">Selecione uma conversa para consultar os detalhes.</p>;
  const latest = classifications[0];
  return <div className="context-sections"><section><h3>Resumo da IA</h3>{latest ? <div className="context-highlight"><span className="context-icon">✦</span><div><strong>{latest.categoria}</strong><small>{latest.requer_revisao ? "Revisão humana necessária" : "Classificação validada"}</small></div></div> : <p className="context-muted">Não disponível</p>}</section><section><h3>Cliente</h3><dl><dt>Nome</dt><dd>{selected.cliente_nome}</dd><dt>WhatsApp</dt><dd>{formatPhone(selected.cliente_telefone)}</dd><dt>Situação</dt><dd><Badge value="Cadastro ativo" /></dd></dl></section><section><h3>Responsável</h3>{selected.vendedor_nome ? <div className="responsible"><span className="avatar avatar-small">{initials(selected.vendedor_nome)}</span><div><strong>{selected.vendedor_nome}</strong><small>Atendimento humano</small></div></div> : <p className="context-muted">Ainda não atribuído</p>}</section><section><h3>Contexto comercial</h3>{commercialContext?.campanha ? <><dl><dt>Campanha</dt><dd>{commercialContext.campanha.nome}</dd><dt>Situação</dt><dd>{commercialContext.campanha.status}</dd></dl><div className="commercial-products">{commercialContext.produtos.map((product) => <div className="commercial-product" key={`${product.codigo}-${product.descricao}`}><strong>{product.codigo} · {product.descricao}</strong><small>{product.unidade} · referência: {formatBrl(product.preco_referencia)}{product.preco_promocional ? ` · promocional: ${formatBrl(product.preco_promocional)}` : ""}</small>{product.texto_oferta && product.texto_oferta !== product.descricao && <small>{product.texto_oferta}</small>}</div>)}</div></> : <p className="context-muted">Campanha: —<br />Oferta: —</p>}</section></div>;
}

function formatBrl(value: string) { return new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(Number(value)); }
