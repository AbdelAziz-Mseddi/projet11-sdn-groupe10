import type { AppDataProvider } from '../services/provider';
import type { Anomaly, Device, FlowRule, Link, Measurement, OperationalEvent, RiskSnapshot, RouteDecision } from '../types/network';

const devices: Device[] = [
  { id: 'H1', role: 'client', kind: 'host', ports: ['eth0 · S1 p1'], address: '10.11.0.11/24' },
  { id: 'S1', role: 'Open vSwitch', kind: 'switch', ports: ['p1 · H1', 'p2 · L12', 'p3 · L13'], dpid: '0000000000000001' },
  { id: 'S2', role: 'Open vSwitch', kind: 'switch', ports: ['p1 · L12', 'p2 · L24', 'p3 · H3'], dpid: '0000000000000002' },
  { id: 'S3', role: 'Open vSwitch', kind: 'switch', ports: ['p1 · L13', 'p2 · L34'], dpid: '0000000000000003' },
  { id: 'S4', role: 'Open vSwitch', kind: 'switch', ports: ['p1 · L24', 'p2 · L34', 'p3 · H2', 'p4 · H4'], dpid: '0000000000000004' },
  { id: 'H2', role: 'service', kind: 'host', ports: ['eth0 · S4 p3'], address: '10.11.0.12/24' },
  { id: 'H3', role: 'traffic generator', kind: 'host', ports: ['eth0 · S2 p3'], address: '10.11.0.13/24' },
  { id: 'H4', role: 'receiver', kind: 'host', ports: ['eth0 · S4 p4'], address: '10.11.0.14/24' },
];
const links: Link[] = [
  { id: 'H1', source: 'H1', target: 'S1', kind: 'access', capacityBps: 100_000_000 },
  { id: 'L12', source: 'S1', target: 'S2', kind: 'transit', delayMs: 2, capacityBps: 10_000_000, branch: 'A' },
  { id: 'L24', source: 'S2', target: 'S4', kind: 'transit', delayMs: 2, capacityBps: 10_000_000, branch: 'A' },
  { id: 'L13', source: 'S1', target: 'S3', kind: 'transit', delayMs: 5, capacityBps: 10_000_000, branch: 'B' },
  { id: 'L34', source: 'S3', target: 'S4', kind: 'transit', delayMs: 5, capacityBps: 10_000_000, branch: 'B' },
  { id: 'H2', source: 'S4', target: 'H2', kind: 'access', capacityBps: 100_000_000 },
  { id: 'P1', source: 'H3', target: 'S2', kind: 'perturbation', capacityBps: 100_000_000 },
  { id: 'P2', source: 'S2', target: 'S4', kind: 'perturbation', capacityBps: 10_000_000 },
  { id: 'P3', source: 'S4', target: 'H4', kind: 'perturbation', capacityBps: 100_000_000 },
];
const directions: [string, string, number | null, number | null, number | null, 'valid' | 'stale'][] = [
  ['S1', 'S2', 3_100_000, 0.31, 2, 'valid'], ['S2', 'S1', 2_800_000, 0.28, 2, 'valid'],
  ['S2', 'S4', 8_200_000, 0.82, 2, 'valid'], ['S4', 'S2', 3_400_000, 0.34, 2, 'valid'],
  ['S1', 'S3', 1_100_000, 0.11, 5, 'valid'], ['S3', 'S1', null, null, null, 'stale'],
  ['S3', 'S4', 1_000_000, 0.10, 5, 'valid'], ['S4', 'S3', 900_000, 0.09, 5, 'valid'],
];
const measurements: Measurement[] = directions.map(([source, target, throughputBps, utilization, latencyMs, validity], index) => ({
  linkId: index < 2 ? 'L12' : index < 4 ? 'L24' : index < 6 ? 'L13' : 'L34', source, target,
  throughputBps, utilization, latencyMs, validity,
  measuredAt: validity === 'stale' ? '11:59:41' : '12:00:00',
  ...(validity === 'stale' ? { note: 'Stale sample retained as missing; it is not zero.' } : {}),
}));
const anomalies: Anomaly[] = [{ id: 'A-01', time: '11:59:50', linkId: 'L24', direction: 'S2 → S4', method: 'Threshold', severity: 'warning', score: null, evidence: 'Utilization 0.82 exceeds illustrative 0.80 threshold for 3 windows.', illustrative: true }];
const risk: RiskSnapshot = { entity: 'L24 · S2 → S4', risk: 0.62, halfLifeSeconds: 30, validity: 'valid', source: 'Threshold anomaly contribution', illustrative: true };
const route: RouteDecision = { id: 'D-0007', previous: 'A', selected: 'B', qosCost: 0.35, riskCost: 0, totalCost: 0.35, generation: 7, reason: 'Illustrative reference decision', illustrative: true };
const flowRules: FlowRule[] = [
  { switchId: 'S1', match: 'in_port=1, ipv4_dst=10.11.0.12', actions: 'output:3', priority: null, generation: 7, installation: 'demo', verification: 'demo', direction: 'forward' },
  { switchId: 'S3', match: 'in_port=1, ipv4_dst=10.11.0.12', actions: 'output:2', priority: null, generation: 7, installation: 'demo', verification: 'demo', direction: 'forward' },
  { switchId: 'S4', match: 'in_port=2, ipv4_dst=10.11.0.12', actions: 'output:3', priority: null, generation: 7, installation: 'demo', verification: 'demo', direction: 'forward' },
  { switchId: 'S4', match: 'in_port=3, ipv4_dst=10.11.0.11', actions: 'output:2', priority: null, generation: 7, installation: 'demo', verification: 'demo', direction: 'reverse' },
  { switchId: 'S3', match: 'in_port=2, ipv4_dst=10.11.0.11', actions: 'output:1', priority: null, generation: 7, installation: 'demo', verification: 'demo', direction: 'reverse' },
  { switchId: 'S1', match: 'in_port=3, ipv4_dst=10.11.0.11', actions: 'output:1', priority: null, generation: 7, installation: 'demo', verification: 'demo', direction: 'reverse' },
];
const events: OperationalEvent[] = [
  { id: 'e1', time: '11:59:58', category: 'InstallResult', component: 'Flow Manager', severity: 'success', generation: 7, detail: 'Generation 7 verification shown in design reference.', illustrative: true },
  { id: 'e2', time: '11:59:55', category: 'RouteDecision', component: 'Routing Engine', severity: 'info', generation: 7, detail: 'Illustrative A → B decision; branch is shared by both directions.', illustrative: true },
  { id: 'e3', time: '11:59:52', category: 'RiskSnapshot', component: 'Risk Engine', severity: 'warning', link: 'L24', detail: 'Risk 0.62 · illustrative demo value.', illustrative: true },
  { id: 'e4', time: '11:59:50', category: 'AnomalySnapshot', component: 'Detector', severity: 'warning', link: 'L24', detail: 'Threshold evidence is illustrative; campaign results are unavailable.', illustrative: true },
  { id: 'e5', time: '11:59:41', category: 'MetricSnapshot', component: 'Collector', severity: 'warning', link: 'L13', detail: 'S3 → S1 stale measurement is retained as missing.', illustrative: true },
];

export const mockProvider: AppDataProvider = {
  mode: 'simulation',
  getTopology: () => ({ devices, links }), getMeasurements: () => measurements,
  getAnomalies: () => anomalies, getRisk: () => risk, getRouteDecision: () => route,
  getFlowRules: () => flowRules, getEvents: () => events,
  getCampaignStatus: () => ({ planned: 150, completed: 0, campaigns: [
    { id: 'B1', purpose: 'QoS and risk comparison', uniqueTrials: 90, variants: 'Q · R · RD30 (30 s)' },
    { id: 'B2', purpose: 'Detection comparison', uniqueTrials: 30, variants: 'Threshold · Isolation Forest · 30 s' },
    { id: 'B3', purpose: 'Risk decay comparison', uniqueTrials: 30, variants: '15 s · 30 s · 60 s' },
  ] }),
};
