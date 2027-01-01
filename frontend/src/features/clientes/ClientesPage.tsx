import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { Badge, EmptyState, Modal, PageHeader, Table } from "../../components/ui";
import { api } from "../../services/api";
import type { Cliente } from "../../types/api";

export function ClientesPage({ onError }: { onError: (message: string) => void }) {
  const [items, setItems] = useState<Cliente[]>([]);
  const [editing, setEditing] = useState<Cliente>();
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [syncFeedback, setSyncFeedback] = useState("");
  const [search, setSearch] = useState("");
  const [searchField, setSearchField] = useState<"codigo" | "nome" | "telefone">("nome");

  const load = () => api.clientes().then(setItems).catch((error) => onError(error.message));
  useEffect(() => { void load(); }, []);

  const normalizedSearch = search.trim().toLocaleLowerCase("pt-BR");
  const searchDigits = search.replace(/\D/g, "");
  const filteredItems = items.filter((item) => {
    if (!normalizedSearch) return true;
    if (searchField === "codigo") return (item.codigo_externo ?? "").toLocaleLowerCase("pt-BR").includes(normalizedSearch);
    if (searchField === "telefone") return searchDigits.length > 0 && item.telefone_e164.replace(/\D/g, "").includes(searchDigits);
    return item.nome.toLocaleLowerCase("pt-BR").includes(normalizedSearch);
  });

  async function synchronize() {
    setSyncing(true);
    setSyncFeedback("");
    try {
      const result = await api.sincronizarForcaVendas();
      setSyncFeedback(`Clientes sincronizados: ${result.clientes_criados + result.clientes_atualizados} (${result.clientes_criados} novos, ${result.clientes_atualizados} atualizados).`);
      await load();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Falha ao sincronizar clientes");
    } finally {
      setSyncing(false);
    }
  }

  async function saveEdit(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    try {
      await api.atualizarCliente(editing.id, {
        nome: editing.nome,
        telefone_e164: editing.telefone_e164,
        autorizado_mensagens_teste: editing.autorizado_mensagens_teste,
      });
      setEditing(undefined);
      await load();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Falha ao atualizar cliente");
    }
  }

  async function deactivate(item: Cliente) {
    if (!window.confirm(`Desativar ${item.nome}? O histórico será preservado.`)) return;
    try {
      await api.desativarCliente(item.id);
      await load();
    } catch (error) {
      onError(error instanceof Error ? error.message : "Falha ao desativar cliente");
    }
  }

  async function deleteClient(item: Cliente) {
    const confirmation = `Excluir permanentemente ${item.nome} (${item.telefone_e164})?\n\nAs conversas, mensagens, atendimentos e demais registros vinculados a este cliente serão removidos. Esta ação não pode ser desfeita.`;
    if (!window.confirm(confirmation)) return;
    setDeletingId(item.id);
    try {
      await api.excluirCliente(item.id);
      await load();
    } catch (error) {
      const message = error instanceof Error ? error.message : "Falha ao excluir cliente";
      onError(message === "Method Not Allowed"
        ? "A API ainda está na versão anterior. Feche o iniciador da Central, abra-o novamente e tente excluir o cliente."
        : message);
    } finally {
      setDeletingId(null);
    }
  }

  return <>
    <PageHeader title="Clientes" subtitle="Importados da Força de Vendas. A autorização para mensagens permanece desmarcada até aprovação explícita." />
    <section className="panel form-panel sync-panel"><h2>Integração Força de Vendas</h2><div className="sync-actions"><button type="button" className="primary" disabled={syncing} onClick={() => void synchronize()}>{syncing ? "Sincronizando..." : "Sincronizar clientes e produtos"}</button>{syncFeedback && <p role="status" aria-live="polite">{syncFeedback}</p>}</div></section>
    <section className="panel search-panel"><label htmlFor="clients-search-field">Pesquisar clientes</label><div className="search-controls"><select id="clients-search-field" value={searchField} onChange={(event) => { setSearchField(event.target.value as typeof searchField); setSearch(""); }}><option value="codigo">Código</option><option value="nome">Nome</option><option value="telefone">Telefone</option></select><input id="clients-search" type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder={`Digite o ${searchField === "codigo" ? "código" : searchField}`} aria-label={`Pesquisar cliente por ${searchField}`} /></div></section>
    {items.length === 0
      ? <section className="panel"><EmptyState message="Nenhum cliente cadastrado." /></section>
      : <Table headers={["Código", "Nome", "WhatsApp", "Homologação", "Situação", "Ações"]}>
        {filteredItems.length === 0 ? <tr><td colSpan={6}><EmptyState message="Nenhum cliente corresponde à pesquisa." /></td></tr> : filteredItems.map((item) => <tr key={item.id}>
          <td>{item.codigo_externo ?? "—"}</td>
          <td><strong>{item.nome}</strong></td>
          <td>{item.telefone_e164}{item.motivo_bloqueio_simulacao?.startsWith("Telefone inválido.") && <small className="client-phone-warning">Telefone inválido; corrija antes de incluir em campanha</small>}</td>
          <td>{item.autorizado_mensagens_teste ? <Badge value="Autorizado" /> : <Badge value="Não autorizado" />}</td>
          <td><Badge value={item.ativo ? "Ativo" : "Inativo"} /></td>
          <td className="actions">
            <button className="small-button" onClick={() => setEditing(item)}>Editar</button>
            <button className="small-button" disabled={!item.ativo} onClick={() => void deactivate(item)}>Desativar</button>
            <button className="small-button danger-button" disabled={deletingId !== null} aria-label={`Excluir cliente ${item.nome}`} onClick={() => void deleteClient(item)}>{deletingId === item.id ? "Excluindo..." : "Excluir"}</button>
          </td>
        </tr>)}
      </Table>}
    {editing && <Modal title="Editar cliente" onClose={() => setEditing(undefined)}>
      <form onSubmit={saveEdit} className="stack-form">
        <label>Nome<input value={editing.nome} onChange={(event) => setEditing({ ...editing, nome: event.target.value })} required /></label>
        <label>WhatsApp<input value={editing.telefone_e164} onChange={(event) => setEditing({ ...editing, telefone_e164: event.target.value })} required /></label>
        <label className="checkbox"><input type="checkbox" checked={editing.autorizado_mensagens_teste} onChange={(event) => setEditing({ ...editing, autorizado_mensagens_teste: event.target.checked })} /> Autorizado para homologação</label>
        <button className="primary">Salvar alterações</button>
      </form>
    </Modal>}
  </>;
}
