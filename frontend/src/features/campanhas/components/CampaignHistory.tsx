import { Badge, EmptyState, Table } from "../../../components/ui";
import type { Campanha } from "../../../types/api";

export function CampaignHistory({ items, onDetails, onSimulate, onEdit, onDelete, sendEnabled, managementReady }: {
  sendEnabled: boolean;
  managementReady: boolean;
  items: Campanha[];
  onDetails: (id: string) => void;
  onSimulate: (campaign: Campanha) => void;
  onEdit: (campaign: Campanha) => void;
  onDelete: (campaign: Campanha) => void;
}) {
  if (!items.length) return <section className="panel"><EmptyState message="Nenhuma campanha cadastrada." /></section>;
  return <Table headers={["Campanha", "Situação", "Itens", "Destinatários", "Mensagem", "Ação"]}>
    {items.map((item) => <tr key={item.id}>
      <td><strong>{item.nome}</strong><small className="table-subtitle">{new Date(item.created_at).toLocaleString("pt-BR")}</small><small className="table-subtitle">{item.inicio_em || item.fim_em ? `Vigência: ${item.inicio_em ?? "sem início"} a ${item.fim_em ?? "sem fim"}` : "Sem período definido"}</small></td>
      <td><Badge value={item.status} />{item.status === "EXPIRADA" && <small className="table-subtitle">Envios encerrados pela data final</small>}</td>
      <td>{item.imagem_mime ? "Imagem" : item.itens_count ?? "—"}</td>
      <td>{item.envio_automatico ? `${item.destinatarios_processados ?? 0}/${item.destinatarios_count ?? "—"} processados` : `${item.destinatarios_simulados ?? 0}/${item.destinatarios_count ?? "—"}`}</td>
      <td><span className="campaign-message-cell">{item.imagem_mime ? "Oferta em imagem" : item.mensagem}</span></td>
      <td>{item.status === "AGUARDANDO_INICIO" ? <span className="muted">Aguardando data de início</span> : item.status === "EXPIRADA" ? <button className="small-button" onClick={() => onDetails(item.id)}>Ver resultado</button> : item.envio_automatico
        ? item.status === "RASCUNHO"
          ? <span className="muted">Aguardando trio</span>
          : <button className="small-button" onClick={() => onDetails(item.id)}>Ver resultado</button>
        : <>{["SIMULADA", "ENVIO_SOLICITADO"].includes(item.status)
          ? <button className="small-button" onClick={() => onDetails(item.id)}>Ver resultado</button>
          : <button className="small-button" onClick={() => onSimulate(item)}>Simular</button>}
          {sendEnabled && item.status === "SIMULADA" && <button className="small-button" onClick={() => onSimulate(item)}>Enviar pendentes</button>}</>}
        {managementReady && <button className="small-button" onClick={() => onEdit(item)}>Editar</button>}
        {managementReady && <button className="small-button" onClick={() => onDelete(item)}>Excluir</button>}
      </td>
    </tr>)}
  </Table>;
}
