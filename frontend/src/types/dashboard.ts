import type { AnomalySnapshot, ContractPath, InstallResult, MetricSnapshot, RiskSnapshot, RouteDecision } from './contracts';

export type Branch = 'A' | 'B';
export type DataMode = 'simulation' | 'replay' | 'live';

export type MetricPoint = { t_monotonic_s: number; data_bps: number | null; utilization: number | null; delay_ms: number | null; loss_ratio: number | null; valid: boolean };

export type DashboardEvent = {
  t_s: number | null;
  category: 'PortStatus' | 'LabEvent' | 'AnomalySnapshot' | 'RouteDecision' | 'InstallResult';
  component: string; severity: 'info' | 'warning' | 'success' | 'critical'; detail: string;
  link: string | null; entity: string | null; generation: number | null;
};

/** Shape served by tools/dashboard_api.py at /api/state. */
export type DashboardState = {
  mode: DataMode;
  source: { run_id: string | null; config_hash: string | null; cursor_s: number | null; t_min_s: number | null; t_max_s: number | null };
  metrics: MetricSnapshot[];
  metric_history: Record<string, MetricPoint[]>;
  anomalies: AnomalySnapshot[];
  confirmed_anomalies: AnomalySnapshot[];
  risk: RiskSnapshot[];
  decisions: RouteDecision[];
  installs: InstallResult[];
  active: { branch: Branch | null; generation: number | null; paths: ContractPath | null };
  events: DashboardEvent[];
};

export type PairedComparison = {
  batch: string; profile: string; candidate: string; reference: string; metric: string;
  planned_pairs: number; usable_pairs: number; candidate_median: number | null; reference_median: number | null; median_paired_delta: number | null;
};

/** Shape served at /api/campaign. */
export type CampaignState = {
  status: string; planned_unique_runs: number; completed_runs: number; current_config_hash: string; source_snapshot: string;
  repetitions: number;
  batches: { id: string; strategies: string[]; profiles: string[]; new_runs: number }[];
  comparisons: PairedComparison[];
};
