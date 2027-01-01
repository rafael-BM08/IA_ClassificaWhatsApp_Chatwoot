import type { FormEvent } from "react";
import { useState } from "react";
import { api } from "../../services/api";
import type { SessionInfo } from "../../types/api";

export function ChangePasswordPage({ onComplete }: { onComplete: (session: SessionInfo) => void }) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault(); setError("");
    if (newPassword !== confirmation) { setError("A confirmação da nova senha não confere."); return; }
    setLoading(true);
    try { await api.trocarSenha(currentPassword, newPassword); onComplete(await api.me()); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Não foi possível alterar a senha."); }
    finally { setLoading(false); }
  }
  return <main className="login-shell"><div className="login-card"><span className="eyebrow">CENTRAL COMERCIAL AV</span><h1>Troca de senha necessária</h1><p className="muted">Por segurança, defina uma nova senha com no mínimo 8 caracteres antes de continuar.</p><form onSubmit={submit}><label>Senha temporária<input autoComplete="current-password" type="password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} required /></label><label>Nova senha<input autoComplete="new-password" type="password" minLength={8} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} required /></label><label>Confirmar nova senha<input autoComplete="new-password" type="password" minLength={8} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} required /></label><button className="primary" disabled={loading}>{loading ? "Alterando..." : "Salvar nova senha"}</button></form>{error && <p className="error">{error}</p>}</div></main>;
}
