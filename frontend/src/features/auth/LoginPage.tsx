import type { FormEvent } from "react";
import { useState } from "react";
import { api } from "../../services/api";
import type { SessionInfo } from "../../types/api";

export function LoginPage({ onLogin, embedded = false }: { onLogin: (session: SessionInfo) => void; embedded?: boolean }) {
  const [username, setUsername] = useState(""); const [password, setPassword] = useState(""); const [error, setError] = useState(""); const [loading, setLoading] = useState(false);
  async function submit(event: FormEvent) { event.preventDefault(); setError(""); setLoading(true); try { if (embedded) await api.campaignsLogin(username, password); else await api.login(username, password); onLogin(embedded ? await api.campaignsMe() : await api.me()); } catch (error) { setError(error instanceof Error ? error.message : "Falha no login"); } finally { setLoading(false); } }
  return <main className="login-shell"><div className="login-card"><span className="eyebrow">CENTRAL COMERCIAL AV</span><h1>{embedded ? "Acesso às Campanhas" : "Acesso à Central"}</h1><p className="muted">Entre com seu usuário individual da Central. Esta sessão é independente do Chatwoot e da sessão geral da Central.</p><form onSubmit={submit}><label>Nome de usuário<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required /></label><label>Senha<input autoComplete="current-password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} required /></label><button className="primary" disabled={loading}>{loading ? "Entrando..." : "Entrar"}</button></form>{error && <p className="error">{error}</p>}</div></main>;
}
