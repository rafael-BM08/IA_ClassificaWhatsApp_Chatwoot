import type { Oferta, Produto } from "../../../types/api";

export type SelectedCampaignItem = { productId: string; offerId?: string };
function brl(value: string | null) { return value == null ? "preço de venda pendente" : new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(Number(value)); }

export function SelectedProducts({ items, products, offers, onRemove }: { items: SelectedCampaignItem[]; products: Produto[]; offers: Oferta[]; onRemove: (productId: string) => void }) {
  if (!items.length) return <p className="empty-selection">Nenhum produto selecionado.</p>;
  return <div className="selected-products">{items.map((selected) => { const product = products.find((item) => item.id === selected.productId); const offer = offers.find((item) => item.id === selected.offerId); if (!product) return null; return <article className="selected-product" key={selected.productId}><div><strong>{product.codigo} · {product.descricao}</strong>{product.preco_referencia != null && <small>{product.unidade_embalagem} · referência: {brl(product.preco_referencia)}</small>}<small>{offer ? `${offer.descricao_comercial} · oferta: ${brl(offer.preco_promocional)}` : "Sem oferta · utiliza preço de referência"}</small></div><button type="button" className="icon-button" onClick={() => onRemove(product.id)} aria-label={`Remover ${product.descricao}`}>×</button></article>; })}</div>;
}
