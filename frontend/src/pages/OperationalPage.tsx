import { useMemo, useState } from 'react';
import type { ReactNode } from 'react';
import { DataTable, ModeBadge, Note, Panel, Sparkline, StatusText } from '../components/shared/Panel';
import { useDashboard } from '../services/DashboardProvider';
import { arcText, branchOf, mbps, metricStatus, ms, num, pathText, pct, rate, REASON_LABEL, seconds } from '../lib/model';
import type { ContractPath, TopologyConfig } from '../types/contracts';
import type { DashboardEvent, PairedComparison } from '../types/dashboard';

// ------------------------------------------------------------------ overview

export function OverviewPage() {
  const { state } = useDashboard();
  const down = [...new Set(state.metrics.filter((m) => m.quality_flags.includes('link_down')).map((m) => m.link_id))];
  const valid = state.metrics.filter((m) => m.valid).length;
  const confirmed = state.anomalies.filter((a) => a.confirmed);
  const risks = state.risk.map((r) => r.risk).filter((r): r is number => r != null);
  const lastDecision = state.decisions.at(-1); const lastInstall = state.installs.at(-1);
  const networkTone = down.length ? 'critical' : confirmed.length ? 'warning' : valid === state.metrics.length && valid ? 'healthy' : 'neutral';
  return <OperationalLayout title="Overview" subtitle="Network state, active route, risk and component outputs at the current time.">
    <Panel title="OPERATIONAL SUMMARY"><DataTable columns={['ITEM', 'STATE', 'DETAIL']} rows={[
      ['Network state', <StatusText tone={networkTone}>{down.length ? `Link down: ${down.join(', ')}` : confirmed.length ? 'Anomaly confirmed' : valid ? 'Nominal' : 'No valid sample'}</StatusText>, `${valid} / ${state.metrics.length} monitored arcs valid`],
      ['Active service branch', <StatusText tone="cyan">{state.active.branch ?? '—'}</StatusText>, state.active.paths ? `${pathText(state.active.paths.aller)} · generation ${state.active.generation} · both directions` : 'No verified installation yet'],
      ['Confirmed anomalies', confirmed.length, confirmed.map((a) => `${arcText(a.entity_id)} (${a.detector_id})`).join(', ') || 'None on the latest window'],
      ['Highest risk', risks.length ? Math.max(...risks).toFixed(3) : null, `${state.risk.length} RiskSnapshot entities`],
      ['Last routing decision', lastDecision ? `#${lastDecision.generation} · ${lastDecision.reason}` : null, lastDecision ? `${seconds(lastDecision.decision_time)} · ${branchOf(lastDecision.old_path) ?? '—'} → ${branchOf(lastDecision.new_path)}` : 'No decision yet'],
      ['Last installation', lastInstall ? <StatusText tone={lastInstall.status === 'SUCCESS' ? 'healthy' : 'critical'}>{lastInstall.status} · {lastInstall.verification_status}</StatusText> : null, lastInstall ? `generation ${lastInstall.generation} · ${((lastInstall.end_time - lastInstall.start_time) * 1000).toFixed(0)} ms` : 'No InstallResult yet'],
    ]} /></Panel>
    <Panel title="OPERATIONAL PIPELINE"><DataTable columns={['STAGE', 'CONTRACT', 'RECORDS AT THIS TIME']} rows={[
      ['Collector', 'MetricSnapshot', `${state.metrics.length} arcs · last window ${seconds(state.metrics[0]?.t_monotonic_s)}`],
      ['Detector', 'AnomalySnapshot', `${state.anomalies.length} arcs · detector ${state.anomalies[0]?.detector_id ?? '—'}`],
      ['Risk engine', 'RiskSnapshot', `${state.risk.length} entities`],
      ['Routing engine', 'RouteDecision', `${state.decisions.length} decisions`],
      ['Flow manager', 'InstallResult', `${state.installs.length} installations`],
    ]} /><div className="panel__note">{state.mode === 'simulation' ? 'Simulated records. Start the bridge (python -m tools.dashboard_api) to read controller journals.' : `Journals of run ${state.source.run_id} · ${state.source.config_hash ?? ''}`}</div></Panel>
    <Panel title="RECENT EVENTS"><EventTable rows={state.events.slice(0, 6)} /></Panel>
  </OperationalLayout>;
}

// ------------------------------------------------------------------ telemetry

export function TelemetryPage() {
  const { state } = useDashboard();
  const rows = state.metrics.map((m) => {
    const history = state.metric_history[m.entity_id] ?? []; const status = metricStatus(m);
    return [m.link_id, arcText(m.entity_id), mbps(m.data_bps), <Sparkline values={history.map((p) => (p.valid ? p.data_bps : null))} max={10_000_000} />,
      pct(m.utilization), ms(m.delay_ms), <Sparkline values={history.map((p) => (p.valid ? p.delay_ms : null))} max={Math.max(20, ...history.map((p) => p.delay_ms ?? 0))} tone="warning" />,
      m.loss_ratio == null ? null : `${(m.loss_ratio * 100).toFixed(1)}%`, <StatusText tone={status.tone}>{status.label}</StatusText>, m.quality_flags.join(', ') || '—'];
  });
  return <OperationalLayout title="Telemetry" subtitle="Eight directed inter-switch arcs. Missing, stale and invalid samples stay distinct from zero.">
    <Panel title="DIRECTIONAL LINK MEASUREMENTS"><DataTable columns={['LINK', 'DIRECTION', 'THROUGHPUT', 'HISTORY (0–10 Mbit/s)', 'UTIL.', 'DELAY', 'DELAY HISTORY', 'LOSS', 'STATUS', 'QUALITY FLAGS']} rows={rows} empty="No MetricSnapshot yet." />
      <div className="panel__note">Capacity 10 Mbit/s per direction · window {state.metrics[0]?.window_s ?? '—'} s · history shows the last {Math.max(0, ...Object.values(state.metric_history).map((h) => h.length))} windows; gaps are invalid windows.</div></Panel>
  </OperationalLayout>;
}

// ------------------------------------------------------------------ detection

export function DetectionPage() {
  const { state } = useDashboard();
  const rows = state.anomalies.map((a) => [arcText(a.entity_id), a.detector_id, a.model_version, a.role, num(a.raw_score), num(a.normalized_score),
    a.confirmed ? <StatusText tone="warning">confirmed</StatusText> : 'no', a.valid ? 'valid' : <StatusText tone="warning">invalid</StatusText>, seconds(a.t_monotonic_s)]);
  return <OperationalLayout title="Anomaly Detection" subtitle="Latest AnomalySnapshot per arc from the active detector (threshold or Isolation Forest).">
    <Panel title="LATEST DETECTOR OUTPUT PER ARC"><DataTable columns={['ARC', 'DETECTOR', 'MODEL', 'ROLE', 'RAW SCORE', 'NORMALIZED', 'CONFIRMED', 'VALIDITY', 'TIME']} rows={rows} empty="No AnomalySnapshot yet." /></Panel>
    <Panel title={`CONFIRMED ANOMALIES · ${state.confirmed_anomalies.length}`}><DataTable columns={['TIME', 'ARC', 'DETECTOR', 'SCORE']} rows={[...state.confirmed_anomalies].reverse().map((a) => [seconds(a.t_monotonic_s), arcText(a.entity_id), a.detector_id, num(a.normalized_score)])} empty="No confirmed anomaly up to this time." />
      <Note>A physical link cut (profile D) is handled as a link failure by the collector, not as an anomaly. Detection comparisons across the campaign are in Experiment Campaigns.</Note></Panel>
  </OperationalLayout>;
}

// ------------------------------------------------------------------ risk

export function RiskPage() {
  const { state } = useDashboard();
  const sorted = [...state.risk].sort((a, b) => (b.risk ?? -1) - (a.risk ?? -1) || a.entity_id.localeCompare(b.entity_id));
  const halfLife = state.risk[0]?.half_life_s ?? 30;
  return <OperationalLayout title="Risk Intelligence" subtitle="Per-arc and per-node risk memory with half-life decay.">
    <Panel title="CURRENT RISK SNAPSHOTS"><DataTable columns={['ENTITY', 'TYPE', 'RISK', 'LAST ALERT', 'HALF-LIFE', 'MEMORY', 'VALIDITY']} rows={sorted.map((r) => [
      r.entity_type === 'link' ? arcText(r.entity_id) : r.entity_id, r.entity_type, num(r.risk), r.last_alert_time == null ? '—' : seconds(r.last_alert_time),
      r.half_life_s == null ? null : `${r.half_life_s} s`, r.memory_mode, r.stale ? <StatusText tone="warning">stale</StatusText> : r.valid ? 'valid' : 'invalid'])} empty="No RiskSnapshot yet." /></Panel>
    <Panel title="DECAY RULE · ONE CONTRIBUTION"><RiskChart halfLives={[15, 30, 60]} current={halfLife} /><Note>R(t) = R₀ · 2^(−Δt / H). Curves show the rule for the three half-lives compared in B3 (RD15, RD30, RD60); the run being shown uses H = {halfLife} s. This chart is the formula, not measured data.</Note></Panel>
    <Panel title="AGGREGATION RULE"><div className="prose-note"><code>r(u → v) = max(R_link, R_node(v))</code> when v is a transit switch; link risk alone applies otherwise. Access links do not take part in risk aggregation.</div></Panel>
  </OperationalLayout>;
}

function RiskChart({ halfLives, current }: { halfLives: number[]; current: number }) {
  const times = Array.from({ length: 25 }, (_, index) => index * 7.5); const color = ['#70B9C8', '#C6A36A', '#79A88A'];
  const x = (time: number) => 50 + time / 180 * 490; const y = (value: number) => 130 - value * 104;
  return <div className="chart-wrap"><svg className="risk-chart" viewBox="0 0 580 160" role="img" aria-label="Risk decay for half-lives of 15, 30 and 60 seconds">
    {[0, .25, .5, .75, 1].map((fraction) => <g key={fraction}><line x1="50" x2="540" y1={y(fraction)} y2={y(fraction)} stroke="#252B2F" /><text x="42" y={y(fraction) + 4} textAnchor="end" className="chart-axis">{fraction.toFixed(2)}</text></g>)}
    {[0, 30, 60, 90, 120, 150, 180].map((time) => <g key={time}><line x1={x(time)} x2={x(time)} y1="130" y2="134" stroke="#596168" /><text x={x(time)} y="151" textAnchor="middle" className="chart-axis">{time} s</text></g>)}
    {halfLives.map((halfLife, index) => <polyline key={halfLife} fill="none" stroke={color[index]} strokeWidth={halfLife === current ? 2.6 : 1.4} points={times.map((time) => `${x(time)},${y(Math.pow(2, -time / halfLife))}`).join(' ')} />)}
  </svg><div className="chart-legend">{halfLives.map((halfLife, index) => <span key={halfLife}><i style={{ background: color[index] }} /> H = {halfLife} s{halfLife === current ? ' (this run)' : ''}</span>)}</div></div>;
}

// ------------------------------------------------------------------ routing

export function RoutingPage() {
  const { state, topology } = useDashboard();
  const r = topology.routing;
  return <OperationalLayout title="Adaptive Routing" subtitle="Bidirectional branch choice: J(X) = C(forward X) + C(reverse X), wₑ = qₑ + λ·rₑ.">
    <Panel title={`ROUTE DECISIONS · ${state.decisions.length}`}><DataTable columns={['GEN', 'TIME', 'REASON', 'TRANSITION', 'QOS COST', 'RISK COST', 'TOTAL', 'PREVIOUS TOTAL', 'GAIN', 'DEGRADED']} rows={[...state.decisions].reverse().map((d) => [
      d.generation, seconds(d.decision_time), <span title={d.reason}>{REASON_LABEL[d.reason] ?? d.reason}</span>, `${branchOf(d.old_path) ?? '—'} → ${branchOf(d.new_path) ?? '—'}`,
      num(d.qos_cost), num(d.risk_cost), num(d.total_cost), num(d.old_total_cost), d.gain == null ? null : pct(d.gain), d.degraded ? <StatusText tone="warning">yes</StatusText> : 'no'])} empty="No RouteDecision yet." />
      <Note>Null costs mean the branch could not be measured at decision time (for example at INIT before the first valid window).</Note></Panel>
    <Panel title="STABILITY GUARDRAILS · config/topology.json"><DataTable columns={['PARAMETER', 'VALUE']} rows={[
      ['Initial λ (risk weight)', r.lambda_initial], ['Minimum gain to switch', pct(r.gain_min)], ['Confirmation', `${r.confirmation_windows} consecutive windows`], ['Minimum hold', `${r.hold_s} s`],
    ]} /></Panel>
  </OperationalLayout>;
}

// ------------------------------------------------------------------ flows

/** Forwarding plan the Flow Manager derives for a path (see controller/flow_manager/rules.py). */
function forwardingPlan(topology: TopologyConfig, paths: ContractPath) {
  const portOf = (node: string, peer: string) => {
    for (const link of topology.links) {
      const [a, b] = link.endpoints;
      if (a.node === node && b.node === peer) return a.port;
      if (b.node === node && a.node === peer) return b.port;
    }
    return null;
  };
  const ip = (host: string) => topology.hosts.find((h) => h.id === host)?.ipv4_cidr.split('/')[0] ?? host;
  const rows: { switch: string; direction: string; inPort: number | null; outPort: number | null; match: string }[] = [];
  for (const [direction, hops] of [['forward', paths.aller], ['reverse', paths.retour]] as const) {
    hops.forEach((node, i) => {
      if (!node.startsWith('s')) return;
      rows.push({ switch: node, direction, inPort: portOf(node, hops[i - 1]), outPort: portOf(node, hops[i + 1]), match: `ipv4_src=${ip(hops[0])}, ipv4_dst=${ip(hops.at(-1)!)}` });
    });
  }
  return rows;
}

export function FlowPage() {
  const { state, topology } = useDashboard();
  const plan = state.active.paths ? forwardingPlan(topology, state.active.paths) : [];
  return <OperationalLayout title="Flow Management" subtitle="OpenFlow 1.3 installation results. Read only: the Flow Manager installs and verifies rules.">
    <Panel title={`INSTALLATIONS · ${state.installs.length}`}><DataTable columns={['GEN', 'STATUS', 'VERIFICATION', 'BRANCH', 'SWITCHES', 'START', 'DURATION', 'ROLLBACK', 'ERROR']} rows={[...state.installs].reverse().map((i) => [
      i.generation, <StatusText tone={i.status === 'SUCCESS' ? 'healthy' : 'critical'}>{i.status}</StatusText>, i.verification_status, branchOf(i.active_paths),
      i.installed_switches.join(', '), seconds(i.start_time), `${((i.end_time - i.start_time) * 1000).toFixed(0)} ms`, i.rollback_performed ? 'yes' : 'no', i.error_code ?? '—'])} empty="No InstallResult yet." /></Panel>
    <Panel title={`ACTIVE FORWARDING PLAN · GENERATION ${state.active.generation ?? '—'}`}><DataTable columns={['SWITCH', 'DIRECTION', 'IN_PORT', 'MATCH', 'ACTION', 'PRIORITY']} rows={plan.map((rule) => [rule.switch.toUpperCase(), rule.direction, rule.inPort, `${rule.match}, ip_proto ∈ {tcp, udp, icmp}`, `output:${rule.outPort}`, '400 · service'])} empty="No verified active path." />
      <Note>Derived from the active path in the last successful InstallResult and the ports in config/topology.json, following controller/flow_manager/rules.py. The fixed h3–h4 rules (priority 250) and probe rules (300) are not shown.</Note></Panel>
  </OperationalLayout>;
}

// ------------------------------------------------------------------ campaigns

const METRIC_LABEL: Record<string, string> = {
  availability_fraction: 'Availability', confirmed_branch_changes: 'Branch changes', event_rtt_p95_ms: 'RTT p95 during event (ms)',
  event_service_goodput_bps: 'Goodput during event', event_udp_loss_ratio: 'UDP loss during event', f1: 'Detection F1',
  false_positive_rate: 'False-positive rate', recall: 'Recall', recovery_time_s: 'Recovery time (s)',
  whole_run_service_goodput_bps: 'Goodput, whole run', whole_run_udp_loss_ratio: 'UDP loss, whole run',
};

function formatValue(metric: string, value: number | null) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  if (metric.endsWith('_bps')) return rate(value);
  if (metric.endsWith('_ratio') || metric === 'availability_fraction' || metric === 'false_positive_rate') return pct(value);
  return Number.isInteger(value) ? String(value) : value.toFixed(3);
}

export function ExperimentsPage() {
  const { campaign } = useDashboard();
  const [batch, setBatch] = useState('B1');
  const metrics = useMemo(() => [...new Set(campaign.comparisons.map((c) => c.metric))], [campaign]);
  const [metric, setMetric] = useState('recovery_time_s');
  const rows: PairedComparison[] = campaign.comparisons.filter((c) => c.batch === batch && c.metric === metric);
  const done = campaign.completed_runs === campaign.planned_unique_runs;
  return <OperationalLayout title="Experiment Campaigns" subtitle={`${campaign.planned_unique_runs} unique 300 s trials · ${campaign.repetitions} repetitions per strategy and profile.`}>
    <Panel title="CAMPAIGN STATUS · results/campaign-status.json"><DataTable columns={['BATCH', 'STRATEGIES', 'PROFILES', 'NEW RUNS']} rows={[
      ...campaign.batches.map((b) => [b.id, b.strategies.join(' · '), b.profiles.join(' · '), b.new_runs]),
      ['Total', '', '', <StatusText tone={done ? 'healthy' : 'warning'}>{campaign.completed_runs} / {campaign.planned_unique_runs} completed</StatusText>],
    ]} /><div className="panel__note">Status: {campaign.status} · {campaign.source_snapshot} · config {campaign.current_config_hash}. B2 and B3 are compared with the RD30 runs of B1.</div></Panel>
    <Panel title="PAIRED COMPARISONS · results/campaign-2026-12-04"><div className="page-actions" role="group" aria-label="Choose batch and metric">
      {campaign.batches.map((b) => <button key={b.id} type="button" className={`button button--small${batch === b.id ? ' button--selected' : ''}`} aria-pressed={batch === b.id} onClick={() => setBatch(b.id)}>{b.id}</button>)}
      <span className="toolbar-divider" />
      <select className="select" value={metric} onChange={(event) => setMetric(event.target.value)} aria-label="Metric">{metrics.map((m) => <option key={m} value={m}>{METRIC_LABEL[m] ?? m}</option>)}</select>
    </div>
      <DataTable columns={['PROFILE', 'CANDIDATE', 'REFERENCE', 'USABLE PAIRS', 'CANDIDATE MEDIAN', 'REFERENCE MEDIAN', 'MEDIAN PAIRED Δ']} rows={rows.map((c) => [
        c.profile, c.candidate, c.reference, `${c.usable_pairs} / ${c.planned_pairs}`, formatValue(metric, c.candidate_median), formatValue(metric, c.reference_median), formatValue(metric, c.median_paired_delta)])} empty="No comparison for this selection." />
      <Note>Null values mean a zero denominator, missing data, or a window that was not reached (see the campaign summary). Profiles (evaluation/runner/scenario.py): N no injection · B 6 Mbit/s, 1200-byte packets · F6 / F12 6 / 12 Mbit/s, 128-byte packets · I intermittent 12 Mbit/s · D L24 cut 60–120 s.</Note></Panel>
  </OperationalLayout>;
}

// ------------------------------------------------------------------ events

const CATEGORIES: ('All' | DashboardEvent['category'])[] = ['All', 'PortStatus', 'LabEvent', 'AnomalySnapshot', 'RouteDecision', 'InstallResult'];

export function EventsPage() {
  const { state } = useDashboard();
  const [category, setCategory] = useState<'All' | DashboardEvent['category']>('All');
  const visible = category === 'All' ? state.events : state.events.filter((event) => event.category === category);
  return <OperationalLayout title="Event History" subtitle="Port status, lab events, confirmed anomalies, route decisions and installations, newest first.">
    <div className="filter-bar" role="group" aria-label="Filter events by category">{CATEGORIES.map((item) => <button className={`button button--small${category === item ? ' button--selected' : ''}`} type="button" key={item} aria-pressed={category === item} onClick={() => setCategory(item)}>{item} {item === 'All' ? state.events.length : state.events.filter((e) => e.category === item).length}</button>)}</div>
    <Panel title={`EVENTS · ${visible.length}`}><EventTable rows={visible} empty="No events in this category." /></Panel>
  </OperationalLayout>;
}

function EventTable({ rows, empty = 'No events yet.' }: { rows: DashboardEvent[]; empty?: string }) {
  const tone = { info: 'neutral', warning: 'warning', success: 'healthy', critical: 'critical' } as const;
  return <DataTable columns={['TIME', 'CATEGORY', 'COMPONENT', 'SEVERITY', 'LINK', 'GEN', 'DETAIL']} empty={empty} rows={rows.map((event) => [
    seconds(event.t_s), event.category, event.component, <StatusText tone={tone[event.severity]}>{event.severity}</StatusText>, event.link ?? '—', event.generation ?? '—', event.detail])} />;
}

function OperationalLayout({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return <div className="operational-page"><header className="page-header"><div><div className="page-title">{title}</div><p>{subtitle}</p></div><ModeBadge /></header><div className="page-sections">{children}</div></div>;
}
