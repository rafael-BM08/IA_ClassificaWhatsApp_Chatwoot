import type { ReactNode } from "react";
import type { UserRole } from "../../types/api";

type Section = "Atendimentos" | "Clientes" | "Produtos" | "Campanhas" | "Configurações" | "Usuários";

const icons: Record<Section, string> = { Atendimentos: "◉", Clientes: "♙", Produtos: "▦", Campanhas: "✦", Configurações: "⚙", Usuários: "♧" };

export function Sidebar({ sections, active, role, name, onNavigate, onLogout }: { sections: readonly Section[]; active: Section; role: UserRole; name: string | null; onNavigate: (section: Section) => void; onLogout: () => void }): ReactNode {
  return <aside className="sidebar"><div className="brand"><span className="brand-mark">AV</span><div><strong>Central Comercial</strong><small>Atendimento inteligente</small></div></div><div className="sidebar-section-label">Menu principal</div><nav aria-label="Menu principal" className="nav-list">{sections.map((section) => <button className={active === section ? "nav-item active" : "nav-item"} key={section} onClick={() => onNavigate(section)}><span className="nav-icon" aria-hidden="true">{icons[section]}</span>{section}</button>)}</nav><div className="sidebar-spacer" /><div className="sidebar-user"><span className="avatar avatar-small">{(name ?? "U").slice(0, 1).toUpperCase()}</span><div><strong>{name ?? "Usuário"}</strong><small>{role === "ADMINISTRADOR" ? "Administrador" : "Vendedor"}</small></div></div><button className="logout-button" onClick={onLogout}><span aria-hidden="true">↪</span>Sair</button></aside>;
}
