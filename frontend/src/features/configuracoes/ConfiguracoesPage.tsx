import { useEffect, useState } from "react";
import { Card, PageHeader } from "../../components/ui";
import { api } from "../../services/api";
import type { SystemStatus } from "../../types/api";

export function ConfiguracoesPage({ onError }: { onError: (message: string) => void }) {
  const [status, setStatus] = useState<SystemStatus>(); const [authorized, setAuthorized] = useState<number>();
  useEffect(() => { void Promise.all([api.status(), api.clientes()]).then(([system, clients]) => { setStatus(system); setAuthorized(clients.filter((client) => client.ativo && client.homologacao && client.autorizado_mensagens_teste && !client.bloqueado).length); }).catch((error) => onError(error.message)); }, [onError]);
  return <><PageHeader title="Configurações" subtitle="Estado operacional do ambiente de homologação." /><div className="settings-grid"><Card title="WhatsApp" value="Conector não configurado" tone="slate" /><Card title="IA local" value={status ? `${status.modelo} · ${status.ollama === "ativo" ? "Disponível" : "Indisponível"}` : "Consultando..."} tone={status?.ollama === "ativo" ? "green" : "amber"} /><Card title="Homologação" value={status?.homologacao ? "Envio real bloqueado" : "Configuração inválida"} tone="amber" /></div><div className="settings-grid"><Card title="Contatos autorizados" value={authorized === undefined ? "Consultando..." : String(authorized)} tone="blue" /><Card title="API" value="127.0.0.1:8000" tone="slate" /><Card title="Proxy local" value="127.0.0.1:8080" tone="slate" /></div><section className="panel"><h2>Integrações</h2><p className="muted">O conector WhatsApp ainda não está configurado. Não há QR Code, conexão ou envio externo nesta etapa.</p><p className="muted">O Ollama é consultado em tempo real e a classificação continua sujeita a revisão humana.</p></section></>;
}
