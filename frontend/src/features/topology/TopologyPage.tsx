import { useMemo, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { RotateCcw } from 'lucide-react';
import { mockProvider } from '../../data/mockProvider';
import { DataTable, Note, Panel, StatusText } from '../../components/shared/Panel';
import type { Branch, Device, Link, Measurement } from '../../types/network';

type Selection = { kind: 'device'; id: string } | { kind: 'link'; id: string } | { kind: 'route'; id: Branch } | null;
const positions: Record<string, [number, number]> = { H1: [30, 180], S1: [190, 180], S2: [400, 100], S3: [400, 260], S4: [610, 180], H2: [770, 180], H3: [240, 20], H4: [620, 20] };
const boxWidth = 64; const boxHeight = 40;
const center = (id: string): [number, number] => [positions[id][0] + boxWidth / 2, positions[id][1] + boxHeight / 2];
const accessLabels: Record<string, string> = { H1: 'H1 · S1', H2: 'S4 · H2', P1: 'H3 · S2', P3: 'S4 · H4' };

function TopologyGraph({ devices, links, branch, selection, setSelection, showPerturbation, showAnomalies, showUtilization, measurements }: {
  devices: Device[]; links: Link[]; branch: Branch; selection: Selection; setSelection: (value: Selection) => void;
  showPerturbation: boolean; showAnomalies: boolean; showUtilization: boolean; measurements: Measurement[];
}) {
  const measurementByLink = new Map(measurements.filter((metric) => metric.source < metric.target).map((metric) => [metric.linkId, metric]));
  const activate = (event: KeyboardEvent<SVGGElement>, callback: () => void) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); callback(); } };
  return <svg className="topology-svg" viewBox="0 0 850 330" role="group" aria-label="Interactive network topology diagram">
    <defs><marker id="arrow-cyan" markerWidth="7" markerHeight="7" refX="5" refY="3.5" orient="auto"><path d="M0,0 L6,3.5 L0,7" fill="none" stroke="#70B9C8" strokeWidth="1.2" /></marker><marker id="arrow-muted" markerWidth="7" markerHeight="7" refX="5" refY="3.5" orient="auto"><path d="M0,0 L6,3.5 L0,7" fill="none" stroke="#596168" strokeWidth="1.2" /></marker><marker id="arrow-amber" markerWidth="7" markerHeight="7" refX="5" refY="3.5" orient="auto"><path d="M0,0 L6,3.5 L0,7" fill="none" stroke="#C6A36A" strokeWidth="1.2" /></marker></defs>
    {links.filter((link) => showPerturbation || link.kind !== 'perturbation').map((link) => {
      const source = center(link.source); const target = center(link.target);
      const perturbation = link.kind === 'perturbation'; const transit = link.kind === 'transit';
      const active = !transit || link.branch === branch;
      const selected = selection?.kind === 'link' && selection.id === link.id;
      const anomalous = showAnomalies && link.id === 'L24';
      const stroke = selected ? '#9FD6E2' : perturbation ? '#C6A36A' : anomalous ? '#C6A36A' : active ? '#70B9C8' : '#596168';
      const bend = link.id === 'P2' ? -11 : 0;
      const d = bend ? `M ${source[0]} ${source[1]} Q ${(source[0] + target[0]) / 2} ${(source[1] + target[1]) / 2 + bend} ${target[0]} ${target[1]}` : `M ${source[0]} ${source[1]} L ${target[0]} ${target[1]}`;
      const metric = measurementByLink.get(link.id);
      const midX = (source[0] + target[0]) / 2; const midY = (source[1] + target[1]) / 2 + bend;
      const label = transit ? `${link.id}${showUtilization ? `  ${metric?.utilization == null ? '—' : `${Math.round(metric.utilization * 100)}%`}` : ''}` : accessLabels[link.id];
      const click = () => setSelection({ kind: 'link', id: link.id });
      return <g key={link.id} role="button" tabIndex={0} aria-label={`${link.kind} link ${link.id}, ${link.source} to ${link.target}`} aria-pressed={selected} className="graph-link" onClick={click} onKeyDown={(event) => activate(event, click)}>
        <path d={d} fill="none" stroke="transparent" strokeWidth="18" />
        <path d={d} fill="none" stroke={stroke} strokeWidth={selected ? 3 : 2} strokeDasharray={perturbation ? '7 5' : undefined} markerEnd={`url(#${perturbation ? 'arrow-amber' : active ? 'arrow-cyan' : 'arrow-muted'})`} />
        {transit && <path d={d} fill="none" stroke={stroke} strokeWidth="1" opacity=".7" markerStart={`url(#${active ? 'arrow-cyan' : 'arrow-muted'})`} />}
        {label && <text x={midX} y={midY + (link.id === 'L13' || link.id === 'L34' ? 20 : -13)} textAnchor="middle" className={`graph-label${anomalous && transit ? ' graph-label--warning' : ''}`}>{label}</text>}
        {anomalous && transit && <circle cx={midX + 29} cy={midY - 9} r="4" fill="#C6A36A" />}
      </g>;
    })}
    {devices.filter((device) => showPerturbation || !['H3', 'H4'].includes(device.id)).map((device) => {
      const [x, y] = positions[device.id]; const selected = selection?.kind === 'device' && selection.id === device.id;
      const click = () => setSelection({ kind: 'device', id: device.id });
      return <g key={device.id} role="button" tabIndex={0} aria-label={`Inspect ${device.id}, ${device.role}`} aria-pressed={selected} className="graph-device" onClick={click} onKeyDown={(event) => activate(event, click)}>
        <rect x={x} y={y} width={boxWidth} height={boxHeight} fill={device.kind === 'host' ? '#090B0D' : '#171C1F'} stroke={selected ? '#70B9C8' : '#3A4349'} strokeWidth={selected ? 2 : 1} />
        <text x={x + boxWidth / 2} y={y + 17} textAnchor="middle" className="device-id">{device.id}</text>
        <text x={x + boxWidth / 2} y={y + 31} textAnchor="middle" className="device-role">{device.kind === 'switch' ? 'OVS' : device.role}</text>
        {showAnomalies && device.id === 'S4' && <circle cx={x + boxWidth - 2} cy={y - 2} r="4" fill="#C6A36A" />}
      </g>;
    })}
  </svg>;
}

function Inspector({ selection, branch, devices, links, measurements }: { selection: Selection; branch: Branch; devices: Device[]; links: Link[]; measurements: Measurement[] }) {
  const heading = selection?.kind === 'device' ? 'DEVICE' : selection?.kind === 'link' ? 'LINK' : selection?.kind === 'route' ? 'SERVICE ROUTE' : 'INSPECTOR';
  const device = selection?.kind === 'device' ? devices.find((item) => item.id === selection.id) : undefined;
  const link = selection?.kind === 'link' ? links.find((item) => item.id === selection.id) : undefined;
  const transit = link?.kind === 'transit';
  const measureRows = transit ? measurements.filter((item) => item.linkId === link.id) : [];
  const selectedBranch = selection?.kind === 'route' ? selection.id : branch;
  const path = selectedBranch === 'A' ? 'H1 → S1 → S2 → S4 → H2' : 'H1 → S1 → S3 → S4 → H2';
  const title = device?.id ?? link?.id ?? (selection?.kind === 'route' ? `Branch ${selection.id}` : 'Nothing selected');
  return <aside className="inspector" aria-label="Contextual inspector"><div className="inspector__eyebrow">INSPECTOR · {heading}</div><div className="inspector__title">{title}</div>
    {device ? <><div className="inspector__sub">{device.role}</div><dl className="inspector__rows">{device.address && <div><dt>Address</dt><dd>{device.address}</dd></div>}{device.dpid && <div><dt>OpenFlow</dt><dd>1.3 · {device.dpid}</dd></div>}<div><dt>Ports</dt><dd>{device.ports.map((port) => <span key={port} className="port-line">{port}</span>)}</dd></div></dl><Note tone="warning">Simulated device inventory. No switch is connected.</Note></> : null}
    {transit && link ? <><div className="inspector__sub">{link.source}–{link.target} · inter-switch</div><dl className="inspector__rows"><div><dt>Capacity</dt><dd>10 Mbit/s / direction</dd></div><div><dt>Baseline delay</dt><dd>{link.delayMs} ms</dd></div>{measureRows.map((metric) => <div key={metric.source}><dt>{metric.source} → {metric.target}</dt><dd className={metric.validity === 'stale' ? 'tone-warning' : ''}>{metric.throughputBps == null ? '—' : `${(metric.throughputBps / 1e6).toFixed(1)} Mbit/s`} · {metric.validity}</dd></div>)}<div><dt>Service branch</dt><dd>{link.branch} · both directions</dd></div><div><dt>Anomaly overlay</dt><dd>{link.id === 'L24' ? 'Illustrative threshold marker' : 'None shown'}</dd></div></dl><Note>{measureRows.some((metric) => metric.validity === 'stale') ? 'Stale measurement remains missing (—), never treated as zero.' : 'Values shown are deterministic simulation data.'}</Note></> : null}
    {link && !transit ? <><div className="inspector__sub">{link.kind} segment</div><dl className="inspector__rows"><div><dt>Endpoints</dt><dd>{link.source} → {link.target}</dd></div><div><dt>Telemetry</dt><dd>Not monitored in directional table</dd></div><div><dt>Capacity</dt><dd>{link.capacityBps / 1e6} Mbit/s</dd></div></dl></> : null}
    {selection?.kind === 'route' ? <><div className="inspector__sub">{path}</div><dl className="inspector__rows"><div><dt>Reverse route</dt><dd>{selectedBranch === 'A' ? 'H2 → S4 → S2 → S1 → H1' : 'H2 → S4 → S3 → S1 → H1'}</dd></div><div><dt>Generation</dt><dd>7 · illustrative</dd></div><div><dt>Branch state</dt><dd>{selectedBranch === branch ? 'Selected route view' : 'Candidate route'}</dd></div></dl><Note tone="warning">Route controls change this simulation view only. No route is installed.</Note></> : null}
    {!selection && <><div className="inspector__sub">Select a switch, host, link, or route.</div><Note>Device ports and directional measurements are shown here.</Note></>}
  </aside>;
}

export default function TopologyPage() {
  const { devices, links } = mockProvider.getTopology(); const measurements = mockProvider.getMeasurements();
  const [branch, setBranch] = useState<Branch>('B'); const [selection, setSelection] = useState<Selection>({ kind: 'link', id: 'L24' });
  const [showPerturbation, setShowPerturbation] = useState(true); const [showAnomalies, setShowAnomalies] = useState(true); const [showUtilization, setShowUtilization] = useState(true);
  const interSwitch = useMemo(() => measurements, [measurements]);
  const rows = interSwitch.map((metric) => [metric.linkId, `${metric.source} → ${metric.target}`, '10 Mbit/s', metric.throughputBps == null ? '—' : `${(metric.throughputBps / 1e6).toFixed(1)} Mbit/s`, metric.utilization == null ? '—' : `${Math.round(metric.utilization * 100)}%`, metric.latencyMs == null ? '—' : `${metric.latencyMs} ms`, metric.validity, metric.measuredAt ?? '—']);
  const reset = () => { setBranch('B'); setSelection(null); setShowPerturbation(true); setShowAnomalies(true); setShowUtilization(true); };
  return <div className="topology-page">
    <div className="topology-toolbar"><span className="toolbar-label">SERVICE ROUTE</span>{(['A', 'B'] as Branch[]).map((option) => <button className={`button button--small${branch === option ? ' button--selected' : ''}`} type="button" key={option} aria-pressed={branch === option} onClick={() => { setBranch(option); setSelection({ kind: 'route', id: option }); }}>Branch {option} · S1–S{option === 'A' ? '2' : '3'}–S4</button>)}<span className="toolbar-divider" />
      <button className={`button button--small${showPerturbation ? ' button--selected-muted' : ''}`} type="button" aria-pressed={showPerturbation} onClick={() => setShowPerturbation((value) => !value)}>Perturbation path <span className="legend-dash" /></button>
      <button className={`button button--small${showAnomalies ? ' button--selected-muted' : ''}`} type="button" aria-pressed={showAnomalies} onClick={() => setShowAnomalies((value) => !value)}>Anomaly overlay</button>
      <button className={`button button--small${showUtilization ? ' button--selected-muted' : ''}`} type="button" aria-pressed={showUtilization} onClick={() => setShowUtilization((value) => !value)}>Utilization labels</button>
      <button className="button button--icon" type="button" onClick={reset} aria-label="Reset topology selection and overlays" title="Reset topology"><RotateCcw size={14} /> Reset</button>
    </div>
    <div className="topology-layout"><Panel title="NETWORK TOPOLOGY · P11-DIAMOND-4S4H" className="graph-panel"><div className="graph-caption"><span>H1–H2 service · generation 7 in reference</span><span>H3–H4 perturbation · fixed path</span></div><TopologyGraph devices={devices} links={links} branch={branch} selection={selection} setSelection={setSelection} showPerturbation={showPerturbation} showAnomalies={showAnomalies} showUtilization={showUtilization} measurements={measurements} /><div className="graph-legend"><span><i className="legend-line legend-line--cyan" /> Active service path · both directions</span><span><i className="legend-line legend-line--muted" /> Inactive branch</span><span><i className="legend-line legend-line--amber" /> Fixed perturbation path</span><span><i className="legend-dot" /> Illustrative anomaly marker</span></div></Panel>
      <Inspector selection={selection} branch={branch} devices={devices} links={links} measurements={measurements} /></div>
    <Panel title="DIRECTIONAL LINK MEASUREMENTS · INTER-SWITCH" className="measurements-panel"><DataTable columns={['LINK', 'DIRECTION', 'CAPACITY', 'THROUGHPUT', 'UTIL.', 'LATENCY', 'VALIDITY', 'LAST MEASURED']} rows={rows} onRowClick={(index) => setSelection({ kind: 'link', id: measurements[index].linkId })} /><div className="table-footnote">Eight directions · stale and invalid values are distinct from zero · deterministic simulation</div></Panel>
    <div className="topology-footnote"><StatusText tone="warning">SIMULATION</StatusText><span>Selected Branch {branch} is a local view only. Forward and reverse paths always use one branch and generation.</span></div>
  </div>;
}
