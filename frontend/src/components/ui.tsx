import type { ReactNode } from "react";
export function PageHeader({ title, subtitle }: { title: string; subtitle: string }) { return <div className="page-header"><div><h2>{title}</h2><p>{subtitle}</p></div></div>; }
export function Card({ title, value, tone }: { title: string; value: string; tone: string }) { return <article className={`metric ${tone}`}><span>{title}</span><strong>{value}</strong></article>; }
export function Badge({ value }: { value: string }) { return <span className="badge">{value}</span>; }
export function Table({ headers, children }: { headers: string[]; children: ReactNode }) { return <section className="panel table-panel"><table><thead><tr>{headers.map((header) => <th key={header}>{header}</th>)}</tr></thead><tbody>{children}</tbody></table></section>; }
export function EmptyState({ message }: { message: string }) { return <p className="empty-state">{message}</p>; }
export function Modal({ title, children, onClose }: { title: string; children: ReactNode; onClose: () => void }) { return <div className="modal-backdrop" role="presentation" onClick={onClose}><div className="modal" role="dialog" aria-modal="true" aria-label={title} onClick={(event) => event.stopPropagation()}><div className="modal-header"><h2>{title}</h2><button className="ghost" onClick={onClose} aria-label="Fechar">×</button></div>{children}</div></div>; }
