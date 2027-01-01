import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { Badge, EmptyState, Modal, PageHeader, Table } from "../../components/ui";
import { api } from "../../services/api";
import type { Oferta, Produto } from "../../types/api";

const money = (value: string | null) => value == null
  ? "Preço de venda não cadastrado"
  : Number(value).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const stockQuantity = (value: string) => Number(value).toLocaleString("pt-BR", { maximumFractionDigits: 3 });
const offerEmpty = { produto_id: "", preco_promocional: "", descricao_comercial: "" };

export function ProdutosPage({ onError }: { onError: (message: string) => void }) {
  const [items, setItems] = useState<Produto[]>([]);
  const [offers, setOffers] = useState<Oferta[]>([]);
  const [offer, setOffer] = useState(offerEmpty);
  const [editingOffer, setEditingOffer] = useState<Oferta>();
  const [syncing, setSyncing] = useState(false);
  const [syncFeedback, setSyncFeedback] = useState("");
  const [search, setSearch] = useState("");

  const load = async () => {
    try {
      const products = await api.produtosAdmin();
      setItems(products.filter((product) => product.custos_filiais?.some((stock) => Number(stock.quantidade_disponivel) > 0)));
      setOffers(await api.ofertas());
    } catch (error) {
      onError(error instanceof Error ? error.message : "Falha ao carregar catálogo");
    }
  };
  useEffect(() => { void load(); }, []);

  const normalizedSearch = search.trim().toLocaleLowerCase("pt-BR");
  const filteredItems = items.filter((item) => item.codigo.toLocaleLowerCase("pt-BR").includes(normalizedSearch)
    || item.descricao.toLocaleLowerCase("pt-BR").includes(normalizedSearch));

  async function synchronize() {
    setSyncing(true);
    setSyncFeedback("");
    try {
      const result = await api.sincronizarForcaVendas();
      setSyncFeedback(
        `Clientes sincronizados: ${result.clientes_criados + result.clientes_atualizados} (${result.clientes_criados} novos, ${result.clientes_atualizados} atualizados). ` +
        `Produtos sincronizados: ${result.produtos_criados + result.produtos_atualizados} (${result.produtos_criados} novos, ${result.produtos_atualizados} atualizados). ` +
        `Estoques com saldo: ${result.estoques_filial_com_saldo}. ` +
        `Clientes sem telefone válido: ${result.clientes_sem_telefone_valido}; conflitos de telefone: ${result.clientes_com_conflito_telefone}.`,
      );
      await load();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Falha ao sincronizar Força de Vendas");
    } finally {
      setSyncing(false);
    }
  }

  async function submitOffer(event: FormEvent) {
    event.preventDefault();
    try {
      await api.criarOferta(offer);
      setOffer(offerEmpty);
      await load();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Falha ao cadastrar oferta");
    }
  }
  async function saveOffer(event: FormEvent) {
    event.preventDefault();
    if (!editingOffer) return;
    try {
      await api.atualizarOferta(editingOffer.id, {
        preco_promocional: editingOffer.preco_promocional,
        descricao_comercial: editingOffer.descricao_comercial,
        validade_inicio: editingOffer.validade_inicio,
        validade_fim: editingOffer.validade_fim,
      });
      setEditingOffer(undefined);
      await load();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Falha ao atualizar oferta");
    }
  }
  return <>
    <PageHeader title="Produtos e ofertas" subtitle="O catálogo vem da Força de Vendas; a tabela mostra código, descrição, custo, vencimento e estoque." />
    <section className="panel form-panel sync-panel">
      <h2>Integração Força de Vendas</h2>
      <p>Consulta somente leitura de clientes, produtos e estoques. Custos aparecem apenas para administradores; clientes importados não recebem autorização de mensagens automaticamente.</p>
      <div className="sync-actions"><button type="button" className="primary" disabled={syncing} onClick={() => void synchronize()}>{syncing ? "Sincronizando..." : "Sincronizar clientes e produtos"}</button>
      {syncFeedback && <p role="status" aria-live="polite">{syncFeedback}</p>}</div>
    </section>
    <section className="panel search-panel"><label htmlFor="products-search">Pesquisar produtos por código ou descrição</label><input id="products-search" type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Digite o código ou a descrição" /></section>
    {items.length === 0
      ? <section className="panel"><EmptyState message="Nenhum produto cadastrado." /></section>
      : <Table headers={["Cod do produto", "Descrição do produto", "Custo", "Vencimento", "Estoque"]}>
        {filteredItems.length === 0 ? <tr><td colSpan={5}><EmptyState message="Nenhum produto corresponde à pesquisa." /></td></tr> : filteredItems.map((item) => <tr key={item.id}>
          <td>{item.codigo}</td><td>{item.descricao}</td>
          <td>{item.custos_filiais?.length
            ? item.custos_filiais.map((stock) => <div key={stock.filial}>{Number(stock.custo_real).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })}</div>)
            : "—"}</td>
          <td>{item.vencimento ? new Date(`${item.vencimento}T00:00:00`).toLocaleDateString("pt-BR") : "—"}</td>
          <td>{item.custos_filiais?.length
            ? item.custos_filiais.map((stock) => <div key={stock.filial}>{stockQuantity(stock.quantidade_disponivel)}</div>)
            : "0"}</td>
        </tr>)}
      </Table>}
    <section className="panel form-panel">
      <h2>Nova oferta</h2>
      <form onSubmit={submitOffer} className="compact-form four-columns">
        <label>Produto<select value={offer.produto_id} onChange={(event) => setOffer({ ...offer, produto_id: event.target.value })} required><option value="">Selecione</option>{items.filter((item) => item.ativo && item.preco_referencia != null).map((item) => <option value={item.id} key={item.id}>{item.codigo} · {item.descricao}</option>)}</select></label>
        <label>Preço promocional<input type="number" min="0" step="0.01" value={offer.preco_promocional} onChange={(event) => setOffer({ ...offer, preco_promocional: event.target.value })} required /></label>
        <label>Descrição comercial<input value={offer.descricao_comercial} onChange={(event) => setOffer({ ...offer, descricao_comercial: event.target.value })} required /></label>
        <button className="primary">Cadastrar oferta</button>
      </form>
    </section>
    <Table headers={["Produto", "Preço normal", "Preço promocional", "Validade", "Situação", "Ações"]}>
      {offers.length === 0 ? <tr><td colSpan={6}><EmptyState message="Nenhuma oferta cadastrada." /></td></tr> : offers.map((item) => {
        const product = items.find((productItem) => productItem.id === item.produto_id);
        return <tr key={item.id}><td>{product?.codigo ?? "Produto indisponível"} · {product?.descricao ?? ""}</td><td>{product ? money(product.preco_referencia) : "—"}</td><td><strong className="discount">{money(item.preco_promocional)}</strong></td><td>{item.validade_fim ? new Date(item.validade_fim).toLocaleDateString("pt-BR") : "Sem prazo"}</td><td><Badge value={item.status} /></td><td><button className="small-button" onClick={() => setEditingOffer(item)}>Editar</button></td></tr>;
      })}
    </Table>
    {editingOffer && <Modal title="Editar oferta" onClose={() => setEditingOffer(undefined)}>
      <form onSubmit={saveOffer} className="stack-form">
        <label>Preço promocional<input type="number" min="0" step="0.01" value={editingOffer.preco_promocional} onChange={(event) => setEditingOffer({ ...editingOffer, preco_promocional: event.target.value })} required /></label>
        <label>Descrição comercial<input value={editingOffer.descricao_comercial} onChange={(event) => setEditingOffer({ ...editingOffer, descricao_comercial: event.target.value })} required /></label>
        <button className="primary">Salvar alterações</button>
      </form>
    </Modal>}
  </>;
}
