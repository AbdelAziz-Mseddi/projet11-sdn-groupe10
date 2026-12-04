import { Bell, CircleHelp, Radio, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import { navigation, type PageId } from '../../app/navigation';

export function AppShell({ page, onNavigate, children }: { page: PageId; onNavigate: (page: PageId) => void; children: ReactNode }) {
  return <div className="app-shell">
    <header className="topbar">
      <div className="brand"><span className="brand__name">PROJET 11</span><span className="brand__descriptor">NETWORK OPERATIONS &amp; INTELLIGENCE</span></div>
      <span className="topbar__location">/ {page}</span>
      <span className="topbar__spacer" />
      <span className="simulation-label"><CircleHelp size={13} aria-hidden="true" /> SIMULATION · deterministic reference data</span>
      <span className="connection"><Radio size={13} aria-hidden="true" /> Controller <b>not connected</b></span>
      <button className="alert-button" type="button" onClick={() => onNavigate('Anomaly Detection')} aria-label="Open anomaly detection; one illustrative alert"><Bell size={14} /><span>1 alert</span></button>
      <span className="demo-time">DEMO CLOCK · 12:00:00</span>
    </header>
    <div className="workspace">
      <aside className="sidebar" aria-label="Main navigation">
        <div className="sidebar__caption">WORKSPACE</div>
        <nav>{navigation.map(({ id, label, icon: Icon }) => <button key={id} type="button" className={`nav-item${page === id ? ' nav-item--active' : ''}`} onClick={() => onNavigate(id)} aria-current={page === id ? 'page' : undefined}><Icon size={15} strokeWidth={1.7} /><span>{label}</span></button>)}</nav>
        <div className="sidebar__footer"><TriangleAlert size={14} /><span>All figures are demo data. Backend status is unknown.</span></div>
      </aside>
      <main className="main-workspace">{children}</main>
    </div>
  </div>;
}
