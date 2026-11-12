import { useEffect, useState } from "react";
import { api } from "../services/api";
import { LoginPage } from "../features/auth/LoginPage";
import { AtendimentosPage } from "../features/atendimentos/AtendimentosPage";
import { CampanhasPage } from "../features/campanhas/CampanhasPage";
import { ClientesPage } from "../features/clientes/ClientesPage";
import { ProdutosPage } from "../features/produtos/ProdutosPage";
import { ConfiguracoesPage } from "../features/configuracoes/ConfiguracoesPage";

const sections = ["Atendimentos", "Clientes", "Produtos", "Campanhas", "Configurações"] as const;
type Section = (typeof sections)[number];

export function App() {
  const [authenticated, setAuthenticated] = useState<boolean>(); const [section, setSection] = useState<Section>("Atendimentos"); const [error, setError] = useState("");
  useEffect(() => { void api.me().then(() => setAuthenticated(true)).catch(() => setAuthenticated(false)); }, []);
  if (authenticated === undefined) return <main className="login-shell"><div className="login-card"><p className="muted">Validando sessão...</p></div></main>;
  if (!authenticated) return <LoginPage onLogin={() => setAuthenticated(true)} />;
  const page = section === "Atendimentos" ? <AtendimentosPage onError={setError} /> : section === "Clientes" ? <ClientesPage onError={setError} /> : section === "Produtos" ? <ProdutosPage onError={setError} /> : section === "Campanhas" ? <CampanhasPage onError={setError} /> : <ConfiguracoesPage onError={setError} />;
  async function logout() { await api.logout().catch(() => undefined); setAuthenticated(false); }
  return <div className="shell"><header className="topbar"><div><span className="eyebrow">CENTRAL COMERCIAL AV</span><h1>Operação comercial</h1></div><div className="top-actions"><div className="status-pill"><span /> Homologação ativa</div><button className="ghost" onClick={() => void logout()}>Sair</button></div></header><div className="homologation-banner">AMBIENTE DE HOMOLOGAÇÃO — ENVIO REAL DESABILITADO</div><div className="layout"><nav className="sidebar" aria-label="Menu principal">{sections.map((item) => <button className={section === item ? "nav-item active" : "nav-item"} key={item} onClick={() => { setSection(item); setError(""); }}>{item}</button>)}</nav><main className="content">{page}</main></div>{error && <div className="toast error">{error}</div>}</div>;
}
