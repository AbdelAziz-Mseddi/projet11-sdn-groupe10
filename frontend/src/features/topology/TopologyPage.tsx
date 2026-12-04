import { useMemo, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { RotateCcw } from 'lucide-react';
import { DataTable, ModeBadge, Note, Panel, StatusText } from '../../components/shared/Panel';
import { useDashboard } from '../../services/DashboardProvider';
import { arcText, mbps, metricStatus, ms, pathText, pct, seconds, topologyModel, type Device, type Link } from '../../lib/model';
import type { MetricSnapshot } from '../../types/contracts';
import type { Branch } from '../../types/dashboard';

type Selection = { kind: 'device'; id: string } | { kind: 'link'; id: string } | { kind: 'route'; id: Branch } | null;
const positions: Record<string, [number, number]> = { h1: [30, 180], s1: [190, 180], s2: [400, 100], s3: [400, 260], s4: [610, 180], h2: [770, 180], h3: [240, 20], h4: [770, 20] };
const boxWidth = 64; const boxHeight = 40;
const center = (id: string): [number, number] => [positions[id][0] + boxWidth / 2, positions[id][1] + boxHeight / 2];
const COLORS = { cyan: '#70B9C8', muted: '#596168', amber: '#C6A36A', red: '#C87575', selected: '#9FD6E2' };

type LinkHealth = { down: boolean; anomalous: boolean; risk: number | null };

function useLinkHealth(links: Link[]) {
  const { state } = useDashboard();
  return useMemo(() => {
    const metricByArc = new Map(state.metrics.map((m) => [m.entity_id, m]));
    const anomalyByArc = new Map(state.anomalies.map((a) => [a.entity_id, a]));
    const riskByArc = new Map(state.risk.map((r) => [r.entity_id, r]));
    const health = new Map<string, LinkHealth>();
    for (const link of links) {
      const down = link.arcs.some((arc) => metricByArc.get(arc)?.quality_flags.includes('link_down'));
      const anomalous = link.arcs.some((arc) => anomalyByArc.get(arc)?.confirmed);
      const risks = link.arcs.map((arc) => riskByArc.get(arc)?.risk).filter((r): r is number => r != null);
      health.set(link.id, { down, anomalous, risk: risks.length ? Math.max(...risks) : null });
    }
    return { health, metricByArc };
  }, [links, state]);
}

function TopologyGraph({ devices, links, branch, selection, setSelection, showPerturbation, showAnomalies, showUtilization }: {
  devices: Device[]; links: Link[]; branch: Branch | null; selection: Selection; setSelection: (value: Selection) => void;
  showPerturbation: boolean; showAnomalies: boolean; showUtilization: boolean;
}) {
  const { health, metricByArc } = useLinkHealth(links);
  const activate = (event: KeyboardEvent<SVGGElement>, callback: () => void) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); callback(); } };
  const servicePath = branch === 'A' ? ['h1', 's1', 's2', 's4', 'h2'] : branch === 'B' ? ['h1', 's1', 's3', 's4', 'h2'] : [];
  const onService = (link: Link) => servicePath.some((n, i) => (n === link.source && servicePath[i + 1] === link.target) || (n === link.target && servicePath[i + 1] === link.source));
  const visibleDevice = (id: string) => showPerturbation || !['h3', 'h4'].includes(id);
  return <svg className="topology-svg" viewBox="0 0 850 330" role="group" aria-label="Interactive network topology diagram">
    {links.filter((link) => visibleDevice(link.source) && visibleDevice(link.target)).map((link) => {
      const [x1, y1] = center(link.source); const [x2, y2] = center(link.target);
      const selected = selection?.kind === 'link' && selection.id === link.id;
      const state = health.get(link.id);
      const active = onService(link);
      const flagged = showAnomalies && (state?.anomalous || (state?.risk ?? 0) > 0);
      const stroke = selected ? COLORS.selected : state?.down ? COLORS.red : flagged ? COLORS.amber : active ? COLORS.cyan : COLORS.muted;
      const midX = (x1 + x2) / 2; const midY = (y1 + y2) / 2;
      const fwd = metricByArc.get(link.arcs[0]); const rev = metricByArc.get(link.arcs[1]);
      const label = link.kind === 'transit'
        ? state?.down ? `${link.id} · DOWN` : `${link.id}${showUtilization ? `  ${pct(fwd?.utilization) ?? '—'} / ${pct(rev?.utilization) ?? '—'}` : ''}`
        : null;
      const fixed = showPerturbation && link.onFixedPath;
      const click = () => setSelection({ kind: 'link', id: link.id });
      const labelY = midY + (link.id === 'L13' || link.id === 'L34' ? 20 : -13);
      return <g key={link.id} role="button" tabIndex={0} aria-label={`${link.kind} link ${link.id}, ${link.source} to ${link.target}${state?.down ? ', down' : ''}`} aria-pressed={selected} className="graph-link" onClick={click} onKeyDown={(event) => activate(event, click)}>
        <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="transparent" strokeWidth="18" />
        <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={stroke} strokeWidth={selected || active ? 3 : 2} strokeDasharray={state?.down ? '3 4' : undefined} />
        {fixed && <line x1={x1} y1={y1 + (link.kind === 'transit' ? 5 : 0)} x2={x2} y2={y2 + (link.kind === 'transit' ? 5 : 0)} stroke={COLORS.amber} strokeWidth="1.2" strokeDasharray="7 5" opacity=".9" />}
        {label && <text x={midX} y={labelY} textAnchor="middle" className={`graph-label${state?.down ? ' graph-label--critical' : flagged ? ' graph-label--warning' : ''}`}>{label}</text>}
        {flagged && !state?.down && <circle cx={midX} cy={midY} r="4" fill={COLORS.amber} />}
      </g>;
    })}
    {devices.filter((device) => visibleDevice(device.id)).map((device) => {
      const [x, y] = positions[device.id]; const selected = selection?.kind === 'device' && selection.id === device.id;
      const click = () => setSelection({ kind: 'device', id: device.id });
      return <g key={device.id} role="button" tabIndex={0} aria-label={`Inspect ${device.id}, ${device.role}`} aria-pressed={selected} className="graph-device" onClick={click} onKeyDown={(event) => activate(event, click)}>
        <rect x={x} y={y} width={boxWidth} height={boxHeight} fill={device.kind === 'host' ? '#090B0D' : '#171C1F'} stroke={selected ? COLORS.cyan : '#3A4349'} strokeWidth={selected ? 2 : 1} />
        <text x={x + boxWidth / 2} y={y + 17} textAnchor="middle" className="device-id">{device.id.toUpperCase()}</text>
        <text x={x + boxWidth / 2} y={y + 31} textAnchor="middle" className="device-role">{device.kind === 'switch' ? 'OVS' : device.role}</text>
      </g>;
    })}
  </svg>;
}

function MetricLine({ metric, entity }: { metric: MetricSnapshot | undefined; entity: string }) {
  const status = metricStatus(metric);
  return <div><dt>{arcText(entity)}</dt><dd>{mbps(metric?.data_bps) ?? '—'} · {ms(metric?.delay_ms) ?? '—'} · <StatusText tone={status.tone}>{status.label}</StatusText></dd></div>;
}

function Inspector({ selection, devices, links }: { selection: Selection; devices: Device[]; links: Link[] }) {
  const { state } = useDashboard();
  const { health, metricByArc } = useLinkHealth(links);
  const heading = selection?.kind === 'device' ? 'DEVICE' : selection?.kind === 'link' ? 'LINK' : selection?.kind === 'route' ? 'SERVICE ROUTE' : 'NO SELECTION';
  const device = selection?.kind === 'device' ? devices.find((item) => item.id === selection.id) : undefined;
  const link = selection?.kind === 'link' ? links.find((item) => item.id === selection.id) : undefined;
  const linkHealth = link ? health.get(link.id) : undefined;
  const title = device?.id.toUpperCase() ?? link?.id ?? (selection?.kind === 'route' ? `Branch ${selection.id}` : 'Nothing selected');
  const activeBranch = state.active.branch;
  const routeBranch = selection?.kind === 'route' ? selection.id : null;
  const routeHops = routeBranch === 'A' ? ['h1', 's1', 's2', 's4', 'h2'] : ['h1', 's1', 's3', 's4', 'h2'];
  return <aside className="inspector" aria-label="Contextual inspector"><div className="inspector__eyebrow">INSPECTOR · {heading}</div><div className="inspector__title">{title}</div>
    {device ? <><div className="inspector__sub">{device.role}</div><dl className="inspector__rows">
      {device.address && <div><dt>Address</dt><dd>{device.address}</dd></div>}
      {device.mac && <div><dt>MAC</dt><dd>{device.mac}</dd></div>}
      {device.dpid && <div><dt>DPID</dt><dd>{device.dpid}</dd></div>}
      <div><dt>Ports</dt><dd>{device.ports.map((port) => <span key={port} className="port-line">{port}</span>)}</dd></div>
    </dl><Note>From config/topology.json.</Note></> : null}
    {link ? <><div className="inspector__sub">{link.source.toUpperCase()}–{link.target.toUpperCase()} · {link.kind === 'transit' ? `inter-switch · branch ${link.branch ?? 'shared'}` : 'access link'}{link.onFixedPath ? ' · on the h3→h4 perturbation path' : ''}</div><dl className="inspector__rows">
      <div><dt>Capacity</dt><dd>{link.capacityBps / 1e6} Mbit/s per direction</dd></div>
      <div><dt>Configured delay</dt><dd>{link.delayMs} ms</dd></div>
      {link.kind === 'transit' ? link.arcs.map((arc) => <MetricLine key={arc} entity={arc} metric={metricByArc.get(arc)} />) : <div><dt>Telemetry</dt><dd>Access links are not monitored</dd></div>}
      {link.kind === 'transit' && <div><dt>Risk (max of arcs)</dt><dd>{linkHealth?.risk == null ? '—' : linkHealth.risk.toFixed(3)}</dd></div>}
      {link.kind === 'transit' && <div><dt>Confirmed anomaly</dt><dd>{linkHealth?.anomalous ? <StatusText tone="warning">yes</StatusText> : 'no'}</dd></div>}
    </dl>{linkHealth?.down ? <Note tone="warning">Collector reports this link down (OpenFlow port status). Its samples are invalid, not zero.</Note> : null}</> : null}
    {routeBranch ? <><div className="inspector__sub">{pathText(routeHops)}</div><dl className="inspector__rows">
      <div><dt>Reverse route</dt><dd>{pathText([...routeHops].reverse())}</dd></div>
      <div><dt>State</dt><dd>{routeBranch === activeBranch ? <StatusText tone="cyan">Active · generation {state.active.generation ?? '—'}</StatusText> : 'Candidate'}</dd></div>
    </dl><Note>Highlighting a branch only changes this view. The Routing Engine chooses the branch and the Flow Manager installs it.</Note></> : null}
    {!selection && <><div className="inspector__sub">Select a switch, host, link, or route.</div><Note>Device ports and directional measurements are shown here.</Note></>}
  </aside>;
}

export default function TopologyPage() {
  const { state, topology } = useDashboard();
  const { devices, links } = useMemo(() => topologyModel(topology), [topology]);
  const activeBranch = state.active.branch;
  const [preview, setPreview] = useState<Branch | null>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [showPerturbation, setShowPerturbation] = useState(true); const [showAnomalies, setShowAnomalies] = useState(true); const [showUtilization, setShowUtilization] = useState(true);
  const branch = preview ?? activeBranch;
  const metrics = state.metrics;
  const rows = metrics.map((m) => {
    const status = metricStatus(m);
    return [m.link_id, arcText(m.entity_id), '10 Mbit/s', mbps(m.data_bps), pct(m.utilization), ms(m.delay_ms), <StatusText tone={status.tone}>{status.label}</StatusText>, seconds(m.t_monotonic_s)];
  });
  const reset = () => { setPreview(null); setSelection(null); setShowPerturbation(true); setShowAnomalies(true); setShowUtilization(true); };
  return <div className="topology-page">
    <div className="topology-toolbar"><span className="toolbar-label">SERVICE ROUTE</span>{(['A', 'B'] as Branch[]).map((option) => <button className={`button button--small${branch === option ? ' button--selected' : ''}`} type="button" key={option} aria-pressed={branch === option} onClick={() => { setPreview(option === activeBranch ? null : option); setSelection({ kind: 'route', id: option }); }}>Branch {option} · S1–S{option === 'A' ? '2' : '3'}–S4{option === activeBranch ? ' · active' : ''}</button>)}<span className="toolbar-divider" />
      <button className={`button button--small${showPerturbation ? ' button--selected-muted' : ''}`} type="button" aria-pressed={showPerturbation} onClick={() => setShowPerturbation((value) => !value)}>Perturbation path <span className="legend-dash" /></button>
      <button className={`button button--small${showAnomalies ? ' button--selected-muted' : ''}`} type="button" aria-pressed={showAnomalies} onClick={() => setShowAnomalies((value) => !value)}>Anomaly / risk overlay</button>
      <button className={`button button--small${showUtilization ? ' button--selected-muted' : ''}`} type="button" aria-pressed={showUtilization} onClick={() => setShowUtilization((value) => !value)}>Utilization labels</button>
      <button className="button button--icon" type="button" onClick={reset} aria-label="Reset topology selection and overlays" title="Reset topology"><RotateCcw size={14} /> Reset</button>
    </div>
    <div className="topology-layout"><Panel title={`NETWORK TOPOLOGY · ${topology.topology_id.toUpperCase()}`} className="graph-panel"><div className="graph-caption"><span>h1–h2 service · {activeBranch ? `branch ${activeBranch} active · generation ${state.active.generation}` : 'no verified installation yet'}{preview ? ` · previewing ${preview}` : ''}</span><span>h3–h4 perturbation · fixed path s2–s4</span></div>
      <div className="graph-scroll"><TopologyGraph devices={devices} links={links} branch={branch} selection={selection} setSelection={setSelection} showPerturbation={showPerturbation} showAnomalies={showAnomalies} showUtilization={showUtilization} /></div>
      <div className="graph-legend"><span><i className="legend-line legend-line--cyan" /> Service path · both directions</span><span><i className="legend-line legend-line--muted" /> Other links</span><span><i className="legend-line legend-line--amber" /> Fixed perturbation path</span><span><i className="legend-line legend-line--red" /> Link down</span><span><i className="legend-dot" /> Confirmed anomaly or risk &gt; 0</span><span>Labels: utilization forward / reverse</span></div></Panel>
      <Inspector selection={selection} devices={devices} links={links} /></div>
    <Panel title="DIRECTIONAL LINK MEASUREMENTS · INTER-SWITCH" className="measurements-panel"><DataTable columns={['LINK', 'DIRECTION', 'CAPACITY', 'THROUGHPUT', 'UTIL.', 'DELAY', 'STATUS', 'WINDOW END']} rows={rows} empty="No MetricSnapshot received yet." onRowClick={(index) => setSelection({ kind: 'link', id: metrics[index].link_id })} /><div className="table-footnote">Eight monitored arcs · invalid samples stay missing (—), never zero · source: MetricSnapshot</div></Panel>
    <div className="topology-footnote"><ModeBadge /><span>Branch buttons only preview a path. Forward and reverse traffic always share one branch and generation.</span></div>
  </div>;
}
