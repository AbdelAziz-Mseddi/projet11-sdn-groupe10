import { useState } from 'react';
import type { ReactNode } from 'react';
import { DataTable, Note, Panel, StatusText } from '../components/shared/Panel';
import { mockProvider } from '../data/mockProvider';
import type { OperationalEvent } from '../types/network';

const provider = mockProvider;
const measurements = provider.getMeasurements();
const metricRows = measurements.map((metric) => [metric.linkId, `${metric.source} → ${metric.target}`, metric.throughputBps == null ? '—' : `${(metric.throughputBps / 1e6).toFixed(1)} Mbit/s`, metric.utilization == null ? '—' : `${(metric.utilization * 100).toFixed(0)}%`, metric.latencyMs == null ? '—' : `${metric.latencyMs} ms`, metric.validity, metric.measuredAt ?? '—']);
const events = provider.getEvents();
const campaign = provider.getCampaignStatus();

export function OverviewPage() {
  const route = provider.getRouteDecision();
  const avgUtil = measurements.filter((item) => item.validity === 'valid' && item.utilization !== null).reduce((sum, item, _, list) => sum + item.utilization! / list.length, 0);
  return <OperationalLayout title="Overview" subtitle="Network state, active route, current risk, and component readiness.">
    <Panel title="OPERATIONAL SUMMARY"><DataTable columns={['ITEM', 'STATE', 'DETAIL']} rows={[
      ['Network state', <StatusText tone="warning">Degraded · demo</StatusText>, 'L24 S2 → S4 utilization 82% (illustrative)'],
      ['Displayed service branch', <StatusText tone="cyan">{route.selected}</StatusText>, 'H1 → S1 → S3 → S4 → H2 · generation 7 · both directions'],
      ['Average valid utilization', `${Math.round(avgUtil * 100)}%`, '7 valid directed measurements; stale sample excluded'],
      ['Anomaly markers', '1 illustrative', 'Threshold · L24 forward · no campaign evaluation'],
      ['Risk snapshot', `${provider.getRisk().risk?.toFixed(2)} · illustrative`, 'L24 contribution · demo value'],
      ['Routing decision', `${route.id} · illustrative`, 'A → B · repository formula documented; costs not measured here'],
      ['Flow installation', 'Not connected', 'No current switch installation status is available'],
    ]} /></Panel>
    <Panel title="OPERATIONAL PIPELINE"><DataTable columns={['STAGE', 'FRONTEND DATA', 'ROLE']} rows={[
      ['Open vSwitch', 'Not connected', 'Switch counters and flow tables'], ['Collector', 'Simulated', 'Eight directional link measurements'], ['Detector', 'Illustrative', 'Threshold / Isolation Forest'], ['Risk Engine', 'Illustrative', 'Risk memory and decay'], ['Routing Engine', 'Illustrative', 'Bidirectional Branch A / B comparison'], ['Flow Manager', 'Not connected', 'OpenFlow 1.3 rule install and verification'],
    ]} /><div className="panel__note">Controller modules exist in the repository. The browser has no connected backend API, so it cannot report their runtime state.</div></Panel>
    <Panel title="RECENT REFERENCE EVENTS"><EventTable rows={events.slice(0, 4)} /></Panel>
  </OperationalLayout>;
}

export function TelemetryPage() {
  const staleCount = measurements.filter((metric) => metric.validity === 'stale').length;
  return <OperationalLayout title="Telemetry" subtitle="Eight directed inter-switch measurements. Missing, stale, and invalid samples remain distinct from zero.">
    <Panel title="DIRECTIONAL LINK MEASUREMENTS"><DataTable columns={['LINK', 'DIRECTION', 'THROUGHPUT', 'UTIL.', 'LATENCY', 'VALIDITY', 'LAST MEASURED']} rows={metricRows} /><div className="panel__note">Capacity: 10 Mbit/s per direction · {staleCount} stale sample retained as missing · reference time 12:00:00 (fixed demo clock).</div></Panel>
    <Panel title="MEASUREMENT HISTORY"><div className="empty-state"><span>Time series unavailable</span><small>The design export does not include historical samples. No chart or live refresh is implied.</small></div></Panel>
  </OperationalLayout>;
}

export function DetectionPage() {
  const anomaly = provider.getAnomalies()[0];
  return <OperationalLayout title="Anomaly Detection" subtitle="Threshold and Isolation Forest comparison. No model performance is claimed.">
    <Panel title="ANOMALY TIMELINE"><DataTable columns={['TIME', 'LINK', 'METHOD', 'SEVERITY', 'SCORE', 'EVIDENCE']} rows={[[anomaly.time, `${anomaly.linkId} · ${anomaly.direction}`, anomaly.method, <StatusText tone="warning">Illustrative</StatusText>, 'Not supplied', anomaly.evidence]]} /><div className="panel__note">Detection marker comes from the design reference mock. It is not a measured model output.</div></Panel>
    <Panel title="ISOLATION FOREST AVAILABILITY"><DataTable columns={['PROPERTY', 'VALUE']} rows={[["Loaded model", 'No'], ['Model artifact', 'Not available to frontend'], ['Active detector', 'Unknown · no connected controller'], ['Anomaly scores', 'Unavailable'], ['Validation / FPR', 'No campaign evaluation result']]} /></Panel>
    <Panel title="METHOD COMPARISON"><DataTable columns={['ASPECT', 'THRESHOLD', 'ISOLATION FOREST']} rows={[["Basis", 'Configured limits and consecutive windows', 'Learned score from a calibrated artifact'], ['Output', 'Triggered / not triggered', 'Raw and normalized score'], ['Measured performance', 'Unavailable', 'Unavailable']]} /><Note tone="warning">Campaign status is planned_not_executed (0 / 150 complete). No detection performance metrics are available.</Note></Panel>
  </OperationalLayout>;
}

export function RiskPage() {
  const halfLives = [15, 30, 60]; const sample = 0.62;
  return <OperationalLayout title="Risk Intelligence" subtitle="Per-arc risk memory, aggregation, and half-life decay.">
    <Panel title="CURRENT RISK SNAPSHOT"><DataTable columns={['ITEM', 'VALUE']} rows={[["Illustrative risk", sample.toFixed(2)], ['Entity', 'L24 · S2 → S4'], ['Contribution', 'Threshold anomaly marker'], ['Runtime validity', 'Not connected · example only']]} /></Panel>
    <Panel title="DECAY OF ONE CONTRIBUTION"><RiskChart halfLives={halfLives} initial={sample} /><DataTable columns={['HALF-LIFE', '+0 s', '+15 s', '+30 s', '+60 s', '+90 s']} rows={halfLives.map((halfLife) => [
      `${halfLife} s`, ...[0, 15, 30, 60, 90].map((seconds) => (sample * Math.pow(2, -seconds / halfLife)).toFixed(3)),
    ])} /><Note>Illustrative single-contribution curve uses the implemented decay rule R(t) = R₀ · 2^(−Δt / H), compared at H = 15, 30, 60 s. The frontend has no live RiskSnapshot.</Note></Panel>
    <Panel title="AGGREGATION RULE"><div className="prose-note"><code>r(u → v) = max(R_link, R_node(v))</code> when v is a transit switch; link risk alone applies otherwise. Aggregation covers transit arcs. The current score above is mock data.</div></Panel>
  </OperationalLayout>;
}

function RiskChart({ halfLives, initial }: { halfLives: number[]; initial: number }) {
  const times = Array.from({ length: 13 }, (_, index) => index * 7.5); const color = ['#70B9C8', '#C6A36A', '#79A88A'];
  const x = (time: number) => 50 + time / 90 * 490; const y = (value: number) => 130 - value / initial * 104;
  return <div className="chart-wrap"><svg className="risk-chart" viewBox="0 0 580 160" role="img" aria-label="Illustrative risk decay for half-lives of 15, 30, and 60 seconds">
    {[0, .25, .5, .75, 1].map((fraction) => <g key={fraction}><line x1="50" x2="540" y1={130 - fraction * 104} y2={130 - fraction * 104} stroke="#252B2F" /><text x="42" y={134 - fraction * 104} textAnchor="end" className="chart-axis">{(fraction * initial).toFixed(2)}</text></g>)}
    {[0, 15, 30, 45, 60, 75, 90].map((time) => <g key={time}><line x1={x(time)} x2={x(time)} y1="130" y2="134" stroke="#596168" /><text x={x(time)} y="151" textAnchor="middle" className="chart-axis">{time}</text></g>)}
    {halfLives.map((halfLife, index) => <polyline key={halfLife} fill="none" stroke={color[index]} strokeWidth="2" points={times.map((time) => `${x(time)},${y(initial * Math.pow(2, -time / halfLife))}`).join(' ')} />)}
  </svg><div className="chart-legend">{halfLives.map((halfLife, index) => <span key={halfLife}><i style={{ background: color[index] }} /> H = {halfLife} s</span>)}</div></div>;
}

export function RoutingPage() {
  const [decision, setDecision] = useState('D-0007');
  return <OperationalLayout title="Adaptive Routing" subtitle="Bidirectional branch choice, guardrails, and installation reconciliation.">
    <Panel title="COST COMPARISON · ILLUSTRATIVE REFERENCE VALUES"><div className="page-actions" role="group" aria-label="Select illustrative routing decision">{['D-0007', 'D-0006', 'D-0005'].map((id) => <button className={`button button--small${decision === id ? ' button--selected' : ''}`} type="button" key={id} aria-pressed={decision === id} onClick={() => setDecision(id)}>{id}</button>)}</div><DataTable columns={['BRANCH', 'QOS COST', 'RISK COST', 'TOTAL', 'STATE']} rows={decision === 'D-0007' ? [['A', 'Illustrative', 'Illustrative', '1.17 · mock', 'Candidate'], ['B', 'Illustrative', 'Illustrative', '0.35 · mock', 'Selected in reference']] : [['A', '—', '—', 'Unavailable', 'Reference history'], ['B', '—', '—', 'Unavailable', 'No measured cost']]} /><Note>Implemented routing cost: J(X) = C(forward X) + C(reverse X); per arc, wₑ = qₑ + λrₑ. Missing required measurements make a branch unmeasurable. Displayed example costs are not recomputed from mock throughput.</Note></Panel>
    <Panel title="STABILITY AND FAILURE GUARDRAILS"><DataTable columns={['CHECK', 'IMPLEMENTATION CONFIGURATION', 'FRONTEND STATE']} rows={[["Minimum gain", '10%', 'Configured'], ['Confirmation', '2 consecutive windows', 'Configured'], ['Minimum hold', '10 s', 'Configured'], ['Install timeout', '2 s', 'Configured'], ['Link failure / readmission', 'Physical status; 2 valid windows to readmit', 'Runtime not connected']]} /></Panel>
    <Panel title="DECISION HISTORY · REFERENCE EXAMPLES"><DataTable columns={['ID', 'TRANSITION', 'STABILITY', 'GENERATION', 'INSTALLATION']} rows={[["D-0007", 'A → B', 'Illustrative', '7', 'Not connected'], ['D-0006', 'A → B', 'Illustrative', '6', 'Partial example; not active'], ['D-0005', 'A → A', '—', '5', 'Reference history']]} /><div className="panel__note">Selection above filters the illustrative cost panel. It does not trigger a route decision.</div></Panel>
  </OperationalLayout>;
}

export function FlowPage() {
  const rules = provider.getFlowRules();
  return <OperationalLayout title="Flow Management" subtitle="OpenFlow 1.3 rule inspection. Read only; no controller is connected.">
    <Panel title="GENERATION 7 · EXAMPLE RULE PLAN"><DataTable columns={['SWITCH', 'DIRECTION', 'MATCH FIELDS', 'ACTIONS', 'PRIORITY', 'GEN', 'INSTALLATION', 'VERIFICATION']} rows={rules.map((rule) => [rule.switchId, rule.direction, rule.match, rule.actions, '400 · service', rule.generation, 'Not connected', 'Unavailable'])} /><Note>Match/action examples are based on the repository flow-rule plan for Branch B. The UI does not claim they are installed or verified. Fixed H3–H4 traffic remains on S2–S4.</Note></Panel>
    <Panel title="INSTALL LIFECYCLE"><DataTable columns={['STAGE', 'STATUS']} rows={[["Route decision", 'Example data only'], ['Prepare / barrier', 'Unavailable'], ['Activation / barrier', 'Unavailable'], ['Verified active generation', 'Unavailable'], ['Backend write controls', 'Not implemented']]} /></Panel>
  </OperationalLayout>;
}

export function ExperimentsPage() {
  return <OperationalLayout title="Experiment Campaigns" subtitle="150 planned unique trials across B1, B2, and B3. Reused RD30 trials are counted once.">
    <Panel title="CAMPAIGN PLAN"><DataTable columns={['CAMPAIGN', 'PURPOSE', 'UNIQUE TRIALS', 'VARIANTS', 'COMPLETED']} rows={[...campaign.campaigns.map((item) => [item.id, item.purpose, item.uniqueTrials, item.variants, '0 · planned']), ['Total', '', campaign.planned, 'RD30 reused by B2 / B3', `${campaign.completed} / ${campaign.planned}`]]} /><div className="panel__note">B1 = 90 (Q, R, RD30); B2 = 30 (threshold / Isolation Forest, RD30); B3 = 30 (15 / 30 / 60 s). RD30 overlap is not double counted.</div></Panel>
    <Panel title="RESULTS"><div className="empty-state"><span>No campaign results available</span><small>{campaign.completed} of {campaign.planned} campaign trials are recorded as complete in results/campaign-status.json. One real pilot exists, but does not count as the full campaign.</small></div><Note tone="warning">Detection performance, recovery, route switching comparisons, and campaign figures are not reported.</Note></Panel>
  </OperationalLayout>;
}

export function EventsPage() {
  const [category, setCategory] = useState<'All' | OperationalEvent['category']>('All');
  const visible = category === 'All' ? events : events.filter((event) => event.category === category);
  const categories: ('All' | OperationalEvent['category'])[] = ['All', 'MetricSnapshot', 'AnomalySnapshot', 'RiskSnapshot', 'RouteDecision', 'InstallResult'];
  return <OperationalLayout title="Event History" subtitle="Typed operational events from the deterministic design reference. These are not controller records.">
    <div className="filter-bar" role="group" aria-label="Filter events by category">{categories.map((item) => <button className={`button button--small${category === item ? ' button--selected' : ''}`} type="button" key={item} aria-pressed={category === item} onClick={() => setCategory(item)}>{item}</button>)}</div>
    <Panel title={`EVENTS · ${visible.length} REFERENCE RECORDS`}><EventTable rows={visible} empty="No events in this category." /><div className="panel__note">Example timestamps and details are taken from the exported design behavior. No event stream or refresh is connected.</div></Panel>
    <Panel title="EVENT TYPES"><div className="event-type-list">{categories.slice(1).map((item) => <span key={item}>{item}</span>)}</div></Panel>
  </OperationalLayout>;
}

function EventTable({ rows, empty = 'No reference events.' }: { rows: OperationalEvent[]; empty?: string }) {
  return <DataTable columns={['TIME', 'CATEGORY', 'COMPONENT', 'SEVERITY', 'LINK', 'GEN', 'DETAIL']} empty={empty} rows={rows.map((event) => [event.time, event.category, event.component, event.severity, event.link ?? '—', event.generation ?? '—', event.detail])} />;
}

function OperationalLayout({ title, subtitle, children }: { title: string; subtitle: string; children: ReactNode }) {
  return <div className="operational-page"><header className="page-header"><div><div className="page-title">{title}</div><p>{subtitle}</p></div><StatusText tone="warning">SIMULATION · BACKEND DISCONNECTED</StatusText></header><div className="page-sections">{children}</div></div>;
}
