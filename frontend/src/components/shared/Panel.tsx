import type { ReactNode } from 'react';

export function Panel({ title, children, className = '' }: { title: string; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}><header className="panel__title">{title}</header>{children}</section>;
}

export function DataTable({ columns, rows, empty = 'No records available.', onRowClick }: { columns: string[]; rows: ReactNode[][]; empty?: string; onRowClick?: (index: number) => void }) {
  return <div className="table-scroll"><table><thead><tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>
    {rows.length ? rows.map((row, index) => <tr key={index} className={onRowClick ? 'table-row--selectable' : undefined} onClick={() => onRowClick?.(index)}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell ?? <span className="missing">— unavailable</span>}</td>)}</tr>) : <tr><td className="empty-cell" colSpan={columns.length}>{empty}</td></tr>}
  </tbody></table></div>;
}

export function StatusText({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'healthy' | 'warning' | 'critical' | 'cyan' }) {
  return <span className={`status-text status-text--${tone}`}>{children}</span>;
}

export function Note({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'warning' }) {
  return <div className={`note note--${tone}`}>{children}</div>;
}
