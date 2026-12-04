import type { ReactNode } from 'react';
import { useDashboard } from '../../services/DashboardProvider';

export function Panel({ title, children, className = '' }: { title: string; children: ReactNode; className?: string }) {
  return <section className={`panel ${className}`}><header className="panel__title">{title}</header>{children}</section>;
}

export function DataTable({ columns, rows, empty = 'No records available.', onRowClick, selectedRow }: { columns: string[]; rows: ReactNode[][]; empty?: string; onRowClick?: (index: number) => void; selectedRow?: number }) {
  return <div className="table-scroll"><table><thead><tr>{columns.map((column) => <th key={column}>{column}</th>)}</tr></thead><tbody>
    {rows.length ? rows.map((row, index) => <tr key={index} className={[onRowClick ? 'table-row--selectable' : '', selectedRow === index ? 'table-row--selected' : ''].join(' ').trim() || undefined} onClick={() => onRowClick?.(index)}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell ?? <span className="missing">—</span>}</td>)}</tr>) : <tr><td className="empty-cell" colSpan={columns.length}>{empty}</td></tr>}
  </tbody></table></div>;
}

export function StatusText({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'healthy' | 'warning' | 'critical' | 'cyan' }) {
  return <span className={`status-text status-text--${tone}`}>{children}</span>;
}

export function Note({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'warning' }) {
  return <div className={`note note--${tone}`}>{children}</div>;
}

const MODE_TEXT = { simulation: 'SIMULATION · simulated traffic', replay: 'REPLAY · recorded run', live: 'LIVE · controller journals' } as const;

export function ModeBadge() {
  const { state } = useDashboard();
  return <span className={`mode-badge mode-badge--${state.mode}`}>{MODE_TEXT[state.mode]}</span>;
}

/** Small inline time-series chart; null samples leave gaps instead of dropping to zero. */
export function Sparkline({ values, max, width = 160, height = 26, tone = 'cyan' }: { values: (number | null)[]; max: number; width?: number; height?: number; tone?: 'cyan' | 'warning' }) {
  if (!values.length) return <span className="missing">—</span>;
  const step = values.length > 1 ? width / (values.length - 1) : 0;
  const segments: string[] = []; let current: string[] = [];
  values.forEach((value, i) => {
    if (value == null) { if (current.length) segments.push(current.join(' ')); current = []; return; }
    current.push(`${(i * step).toFixed(1)},${(height - 2 - Math.min(value / max, 1) * (height - 4)).toFixed(1)}`);
  });
  if (current.length) segments.push(current.join(' '));
  return <svg className={`sparkline sparkline--${tone}`} width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
    {segments.map((points, i) => <polyline key={i} points={points} fill="none" strokeWidth="1.4" />)}
  </svg>;
}
