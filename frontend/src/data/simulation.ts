// Fallback data when the dashboard bridge (tools/dashboard_api.py) is not running.
// Topology and campaign facts come from the repository files themselves; only the
// traffic figures below are simulated, and every view labels them as such.
import topologyJson from '../../../config/topology.json';
import benchmarksJson from '../../../config/benchmarks.json';
import campaignStatusJson from '../../../results/campaign-status.json';
import comparisonsCsv from '../../../results/campaign-2026-12-04/comparaisons-appariees.csv?raw';
import type { MetricSnapshot, TopologyConfig } from '../types/contracts';
import type { CampaignState, DashboardState, MetricPoint, PairedComparison } from '../types/dashboard';

export const bundledTopology = topologyJson as unknown as TopologyConfig;

const envelope = { schema_version: 'collective-1.1', run_id: 'simulation', config_hash: 'simulation' };
const T = 120;
// Service h1-h2 on branch A at ~3 Mbit/s; perturbation h3-h4 adds ~5 Mbit/s on s2->s4.
const simulated: Record<string, [number, number]> = {
  's1->s2': [3_050_000, 14], 's2->s1': [180_000, 14], 's2->s4': [8_100_000, 16], 's4->s2': [190_000, 15],
  's1->s3': [12_000, 11], 's3->s1': [12_000, 11], 's3->s4': [12_000, 11], 's4->s3': [12_000, 11],
};

function metric(entity: string, linkId: string, t: number, bps: number, delay: number): MetricSnapshot {
  return {
    ...envelope, entity_id: entity, link_id: linkId, direction: entity.replace('->', '>'), t_monotonic_s: t, window_s: 2,
    data_bps: bps, data_pps: Math.round(bps / 8 / 1400), mean_packet_bytes: 1400, flow_bps: null, delay_ms: delay,
    utilization: bps / 10_000_000, loss_ratio: 0, data_valid: true, qos_valid: true, valid: true, quality_flags: [],
  };
}

export function simulationState(): DashboardState {
  const metrics: MetricSnapshot[] = []; const history: Record<string, MetricPoint[]> = {};
  for (const arc of bundledTopology.monitored_arcs) {
    const [linkId, dir] = arc.split(':'); const entity = dir.replace('>', '->'); const [bps, delay] = simulated[entity];
    history[entity] = Array.from({ length: 60 }, (_, i) => {
      const t = T - (59 - i) * 2; const wobble = 1 + 0.04 * Math.sin(i * 0.7 + entity.length);
      return { t_monotonic_s: t, data_bps: bps * wobble, utilization: (bps * wobble) / 10_000_000, delay_ms: delay * wobble, loss_ratio: 0, valid: true };
    });
    metrics.push(metric(entity, linkId, T, bps, delay));
  }
  const pathA = { aller: bundledTopology.paths.A, retour: [...bundledTopology.paths.A].reverse() };
  return {
    schema_version: 'dashboard-1.0',
    mode: 'simulation',
    source: { run_id: 'simulation', config_hash: null, cursor_s: T, t_min_s: 0, t_max_s: T },
    metrics, metric_history: history,
    anomalies: [], confirmed_anomalies: [],
    risk: bundledTopology.monitored_arcs.map((arc) => ({
      ...envelope, entity_id: arc.split(':')[1].replace('>', '->'), entity_type: 'link' as const, t_monotonic_s: T,
      risk: 0, last_alert_time: null, half_life_s: 30, memory_mode: 'decay', valid: true, stale: false,
    })),
    decisions: [{
      ...envelope, flow_id: 'h1-h2', direction: 'aller_retour', old_path: null, new_path: pathA, qos_cost: null, risk_cost: null,
      total_cost: null, old_total_cost: null, gain: null, snapshot_time_s: 10, decision_time: 10, reason: 'INIT', degraded: true, generation: 1,
    }],
    installs: [{
      ...envelope, flow_id: 'h1-h2', generation: 1, status: 'SUCCESS', start_time: 10, end_time: 10.05, active_generation: 1,
      active_paths: pathA, installed_switches: ['s1', 's2', 's4'], verification_status: 'PASSED', error_code: null, error_message: null, rollback_performed: false,
    }],
    active: { branch: 'A', generation: 1, paths: pathA },
    events: [
      { t_s: 10.05, category: 'InstallResult', component: 'Flow Manager', severity: 'success', detail: 'SUCCESS · verification PASSED · switches s1, s2, s4 (simulated)', link: null, entity: null, generation: 1 },
      { t_s: 10, category: 'RouteDecision', component: 'Routing Engine', severity: 'info', detail: 'INIT · — → A (simulated)', link: null, entity: null, generation: 1 },
    ],
  };
}

export function parseComparisons(csv: string): PairedComparison[] {
  const [header, ...lines] = csv.replace(/^﻿/, '').trim().split(/\r?\n/);
  const keys = header.split(',');
  return lines.map((line) => {
    const cells = line.split(',');
    const row: Record<string, string | number | null> = {};
    keys.forEach((key, i) => {
      const value = cells[i]; const number = Number(value);
      row[key] = value === '' || value === undefined ? null : Number.isFinite(number) ? number : value;
    });
    return row as unknown as PairedComparison;
  });
}

export function bundledCampaign(): CampaignState {
  const b = benchmarksJson as unknown as Record<string, { strategies: string[]; profiles: string[]; new_runs: number }> & { repetitions: number };
  const s = campaignStatusJson as unknown as { status: string; planned_unique_runs: number; completed_runs: number; current_config_hash: string; source_snapshot: string };
  return {
    schema_version: 'dashboard-1.0',
    status: s.status, planned_unique_runs: s.planned_unique_runs, completed_runs: s.completed_runs,
    current_config_hash: s.current_config_hash, source_snapshot: s.source_snapshot, repetitions: b.repetitions,
    batches: ['B1', 'B2', 'B3'].map((id) => ({ id, strategies: b[id].strategies, profiles: b[id].profiles, new_runs: b[id].new_runs })),
    comparisons: parseComparisons(comparisonsCsv),
  };
}
