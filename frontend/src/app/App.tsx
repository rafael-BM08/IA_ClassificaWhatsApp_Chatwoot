import { useEffect, useState } from "react";
import { api } from "../services/api";
import { LoginPage } from "../features/auth/LoginPage";
import { ChangePasswordPage } from "../features/auth/ChangePasswordPage";
import { AtendimentosPage } from "../features/atendimentos/AtendimentosPage";
import { CampanhasPage } from "../features/campanhas/CampanhasPage";
import { ClientesPage } from "../features/clientes/ClientesPage";
import { ProdutosPage } from "../features/produtos/ProdutosPage";
import { ConfiguracoesPage } from "../features/configuracoes/ConfiguracoesPage";
import { UsuariosPage } from "../features/usuarios/UsuariosPage";
import type { SessionInfo } from "../types/api";
import { Header } from "../components/layout/Header";
import { Sidebar } from "../components/layout/Sidebar";

const sections = ["Atendimentos", "Clientes", "Produtos", "Campanhas", "Configurações", "Usuários"] as const;
type Section = (typeof sections)[number];

function requestedSection(): Section {
  return new URLSearchParams(window.location.search).get("section") === "campanhas"
    ? "Campanhas"
    : "Atendimentos";
}

export function App() {
  const embeddedCampaigns = new URLSearchParams(window.location.search).get("embedded") === "campaigns";
  const [realIndividualSendEnabled, setRealIndividualSendEnabled] = useState(false);
  const [campaignSendEnabled, setCampaignSendEnabled] = useState(false);
  const [session, setSession] = useState<SessionInfo>(); const [checked, setChecked] = useState(false); const [section, setSection] = useState<Section>(requestedSection); const [error, setError] = useState("");
  useEffect(() => { void (embeddedCampaigns ? api.campaignsMe() : api.me()).then(setSession).catch(() => setSession(undefined)).finally(() => setChecked(true)); }, []);
  useEffect(() => { const invalidate = () => { setSession(undefined); setSection("Atendimentos"); setError(""); }; window.addEventListener("ccav:session-invalid", invalidate); return () => window.removeEventListener("ccav:session-invalid", invalidate); }, []);
  useEffect(() => { setRealIndividualSendEnabled(false); setCampaignSendEnabled(false); if (session) { void api.whatsappConfiguracao().then((config) => { setRealIndividualSendEnabled(config.primeiro_contato_habilitado); setCampaignSendEnabled(config.campanhas_reais); }).catch(() => { setRealIndividualSendEnabled(false); setCampaignSendEnabled(false); }); } }, [session]);
  if (!checked) return <main className="login-shell"><div className="login-card"><p className="muted">Validando sessão...</p></div></main>;
  if (!session) return <LoginPage embedded={embeddedCampaigns} onLogin={(nextSession) => { setSection(requestedSection()); setError(""); setSession(nextSession); }} />;
  if (session.troca_senha_obrigatoria) return <ChangePasswordPage onComplete={setSession} />;
  const isAdmin = session.tipo_usuario === "ADMINISTRADOR";
  const availableSections = isAdmin ? sections : ["Atendimentos", "Campanhas"] as const;
  const activeSection = isAdmin || section === "Atendimentos" || section === "Campanhas" ? section : "Atendimentos";
  const page = activeSection === "Atendimentos" ? <AtendimentosPage userId={session.user_id} role={session.tipo_usuario} onError={setError} /> : activeSection === "Clientes" ? <ClientesPage onError={setError} /> : activeSection === "Produtos" ? <ProdutosPage onError={setError} /> : activeSection === "Campanhas" ? <CampanhasPage role={session.tipo_usuario} onError={setError} /> : activeSection === "Usuários" ? <UsuariosPage onError={setError} /> : <ConfiguracoesPage role={session.tipo_usuario} onError={setError} />;
  async function logout() { if (embeddedCampaigns) await api.campaignsLogout().catch(() => undefined); else await api.logout().catch(() => undefined); setSection("Atendimentos"); setError(""); setSession(undefined); }
  const titles: Record<Section, [string, string]> = { Atendimentos: ["Atendimentos", "Acompanhe e conduza conversas que precisam de atenção."], Clientes: ["Clientes", "Contatos autorizados para as simulações de homologação."], Produtos: ["Produtos e ofertas", "Catálogo comercial e preços promocionais."], Campanhas: ["Campanhas", "Prepare e simule comunicações promocionais."], Configurações: ["Configurações", "Estado operacional e integrações planejadas."], Usuários: ["Usuários", "Controle de acesso e operadores da Central."] };
  if (embeddedCampaigns) return <div className="embedded-campaigns"><header className="embedded-campaigns-header"><strong>Campanhas</strong><div><span>{session.nome}</span><button type="button" className="ghost" onClick={() => void logout()}>Sair</button></div></header><div className="homologation-banner"><span>AMBIENTE DE HOMOLOGAÇÃO</span> - {campaignSendEnabled ? "CAMPANHAS MANUAIS ATÉ QUATRO CONTATOS; IMAGENS AUTOMÁTICAS EM LOTES DE TRÊS AUTORIZADOS" : "ENVIO REAL DESABILITADO; SOMENTE SIMULAÇÃO"}</div><main className="embedded-campaigns-content"><CampanhasPage role={session.tipo_usuario} onError={setError} /></main>{error && <div className="toast error" role="alert">{error}</div>}</div>;
  return <div className="shell"><Sidebar sections={availableSections} active={activeSection} role={session.tipo_usuario} name={session.nome} onNavigate={(next) => { setSection(next); setError(""); }} onLogout={() => void logout()} /><div className="workspace"><Header title={titles[activeSection][0]} subtitle={titles[activeSection][1]} role={session.tipo_usuario} name={session.nome} /><div className="homologation-banner"><span>AMBIENTE DE HOMOLOGAÇÃO</span> - {activeSection === "Campanhas" && campaignSendEnabled ? "IMAGENS AUTOMÁTICAS EM LOTES DE TRÊS CONTATOS AUTORIZADOS" : realIndividualSendEnabled ? "ENVIO REAL INDIVIDUAL AUTORIZADO" : "ENVIO REAL DESABILITADO"}</div><main className="content">{page}</main></div>{error && <div className="toast error" role="alert">{error}</div>}</div>;
}
