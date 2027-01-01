import type { ReactNode } from "react";
import type { UserRole } from "../../types/api";

export function Header({ title, subtitle, role, name }: { title: string; subtitle: string; role: UserRole; name: string | null }): ReactNode {
  return <header className="app-header"><div><p className="header-kicker">CENTRAL COMERCIAL AV</p><h1>{title}</h1><p className="header-subtitle">{subtitle}</p></div><div className="header-meta"><span className="homologation-pill"><i /> Homologação ativa</span><div className="header-identity"><span className="avatar avatar-medium">{(name ?? "U").slice(0, 1).toUpperCase()}</span><div><strong>{name ?? "Usuário"}</strong><small>{role === "ADMINISTRADOR" ? "Administrador" : "Vendedor"}</small></div></div></div></header>;
}
