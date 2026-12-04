import { Bell, Pause, Play, Radio, RefreshCw, TriangleAlert } from 'lucide-react';
import type { ReactNode } from 'react';
import { navigation, type PageId } from '../../app/navigation';
import { REPLAY_SPEEDS, useDashboard } from '../../services/DashboardProvider';
import { seconds } from '../../lib/model';
import { ModeBadge } from '../shared/Panel';

export function AppShell({ page, onNavigate, children }: { page: PageId; onNavigate: (page: PageId) => void; children: ReactNode }) {
  const { state, connected, error, retry } = useDashboard();
  const alerts = new Set(state.metrics.filter((m) => m.quality_flags.includes('link_down')).map((m) => m.link_id)).size + state.anomalies.filter((a) => a.confirmed).length;
  return <div className="app-shell">
    <header className="topbar">
      <div className="brand"><span className="brand__name">SENTINELLE</span><span className="brand__descriptor">RISK-AWARE ADAPTIVE ROUTING · PROJET 11</span></div>
      <span className="topbar__location">/ {page}</span>
      <span className="topbar__spacer" />
      <ModeBadge />
      <span className="connection"><Radio size={13} aria-hidden="true" /> {connected
        ? <>Bridge <b className="connection--ok">connected</b>{state.source.run_id ? <> · run <b className="connection--ok">{state.source.run_id}</b></> : null}</>
        : <>Bridge <b>not running</b> <button type="button" className="link-button" onClick={retry} title={error ?? undefined}><RefreshCw size={11} /> retry</button></>}</span>
      <button className="alert-button" type="button" onClick={() => onNavigate('Anomaly Detection')} aria-label={`Open anomaly detection; ${alerts} active alerts`} disabled={!alerts}><Bell size={14} /><span>{alerts} alert{alerts === 1 ? '' : 's'}</span></button>
      <span className="demo-time">{state.mode === 'live' ? 'LIVE' : state.mode.toUpperCase()} · {seconds(state.source.cursor_s)}</span>
    </header>
    <ReplayBar />
    <div className="workspace">
      <aside className="sidebar" aria-label="Main navigation">
        <div className="sidebar__caption">WORKSPACE</div>
        <nav>{navigation.map(({ id, label, icon: Icon }) => <button key={id} type="button" className={`nav-item${page === id ? ' nav-item--active' : ''}`} onClick={() => onNavigate(id)} aria-current={page === id ? 'page' : undefined}><Icon size={15} strokeWidth={1.7} /><span>{label}</span></button>)}</nav>
        <div className="sidebar__footer"><TriangleAlert size={14} /><span>{state.mode === 'simulation'
          ? 'Traffic figures are simulated. Start tools/dashboard_api.py to see controller records.'
          : state.mode === 'replay' ? 'Replaying recorded controller journals. Read only.' : 'Live controller journals. Read only: the controller decides and installs routes.'}</span></div>
      </aside>
      <main className="main-workspace">{children}</main>
    </div>
  </div>;
}

function ReplayBar() {
  const { state, replay } = useDashboard();
  const { t_min_s: min, t_max_s: max, cursor_s: cursor } = state.source;
  if (!replay || min === null || max === null) return null;
  return <div className="replay-bar" role="group" aria-label="Replay controls">
    <button type="button" className="button button--small" onClick={() => replay.setPlaying(!replay.playing)} aria-label={replay.playing ? 'Pause replay' : 'Play replay'}>
      {replay.playing ? <Pause size={13} /> : <Play size={13} />} {replay.playing ? 'Pause' : 'Play'}
    </button>
    <input type="range" min={min} max={max} step={0.5} value={cursor ?? max} aria-label="Replay time"
      onChange={(event) => { replay.setPlaying(false); replay.seek(Number(event.target.value)); }} />
    <select className="select" value={replay.speed} onChange={(event) => replay.setSpeed(Number(event.target.value))} aria-label="Replay speed">{REPLAY_SPEEDS.map((x) => <option key={x} value={x}>{x}×</option>)}</select>
    <span className="replay-bar__time">{seconds(cursor)} / {seconds(max)}</span>
  </div>;
}
