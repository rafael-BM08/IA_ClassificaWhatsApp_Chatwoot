import type { FormEvent } from "react";
import { useEffect, useState } from "react";
import { Badge, EmptyState, PageHeader, Table } from "../../components/ui";
import { api } from "../../services/api";
import type { Usuario } from "../../types/api";

const empty = { nome: "", nome_usuario: "", password: "", tipo_usuario: "VENDEDOR" };

export function UsuariosPage({ onError }: { onError: (message: string) => void }) {
  const [items, setItems] = useState<Usuario[]>([]); const [form, setForm] = useState(empty); const [busyId, setBusyId] = useState<string | null>(null);
  const load = () => api.usuarios().then(setItems).catch((error) => onError(error.message));
  useEffect(() => { void load(); }, []);
  async function submit(event: FormEvent) { event.preventDefault(); try { await api.criarUsuario(form); setForm(empty); await load(); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao criar usuário"); } }
  async function toggle(user: Usuario) { try { await api.atualizarStatusUsuario(user.id, !user.ativo); await load(); } catch (error) { onError(error instanceof Error ? error.message : "Falha ao atualizar usuário"); } }
  async function remove(user: Usuario) {
    if (!window.confirm(`Excluir o acesso de ${user.nome}? Ele sairá da lista e não poderá mais entrar. O histórico será preservado.`)) return;
    setBusyId(user.id);
    try { await api.excluirUsuario(user.id); await load(); }
    catch (error) { onError(error instanceof Error ? error.message : "Falha ao excluir usuário"); }
    finally { setBusyId(null); }
  }
  return <><PageHeader title="Usuários" subtitle="Gerencie administradores e vendedores. Senhas nunca são exibidas." /><section className="panel form-panel"><form onSubmit={submit} className="compact-form"><label>Nome completo<input value={form.nome} onChange={(event) => setForm({ ...form, nome: event.target.value })} required /></label><label>Usuário<input value={form.nome_usuario} onChange={(event) => setForm({ ...form, nome_usuario: event.target.value })} required /></label><label>Perfil<select value={form.tipo_usuario} onChange={(event) => setForm({ ...form, tipo_usuario: event.target.value })}><option value="VENDEDOR">Vendedor</option><option value="ADMINISTRADOR">Administrador</option></select></label><label>Senha temporária segura<input type="password" minLength={8} value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} required /></label><button className="primary">Criar usuário</button></form></section>{items.length === 0 ? <section className="panel"><EmptyState message="Nenhum usuário individual cadastrado. Use o procedimento seguro do servidor para o primeiro administrador." /></section> : <Table headers={["Nome", "Usuário", "Perfil", "Situação", "Último login", "Ação"]}>{items.map((user) => <tr key={user.id}><td>{user.nome}</td><td>{user.nome_usuario ?? "Sem credencial"}</td><td>{user.tipo_usuario ?? "Pendente"}</td><td><Badge value={user.ativo ? "Ativo" : "Inativo"} /></td><td>{user.ultimo_login_em ? new Date(user.ultimo_login_em).toLocaleString("pt-BR") : "Nunca"}</td><td><div className="user-actions"><button type="button" className="small-button" disabled={busyId !== null} onClick={() => void toggle(user)}>{user.ativo ? "Desativar" : "Ativar"}</button><button type="button" className="small-button danger-button" disabled={busyId !== null} onClick={() => void remove(user)} aria-label={`Excluir usuário ${user.nome}`}>Excluir</button></div></td></tr>)}</Table>}</>;
}
