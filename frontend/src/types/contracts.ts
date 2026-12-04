// Mirrors contracts/*.schema.json (collective-1.1). Missing values stay null.

type Envelope = { schema_version: string; run_id: string; config_hash: string };

export type ContractPath = { aller: string[]; retour: string[] };

export type MetricSnapshot = Envelope & {
  entity_id: string; link_id: string; direction: string; t_monotonic_s: number; window_s: number;
  data_bps: number | null; data_pps: number | null; mean_packet_bytes: number | null; flow_bps: number | null;
  delay_ms: number | null; utilization: number | null; loss_ratio: number | null;
  data_valid: boolean; qos_valid: boolean; valid: boolean; quality_flags: string[];
};

export type AnomalySnapshot = Envelope & {
  entity_id: string; t_monotonic_s: number; detector_id: string; model_version: string; role: string;
  raw_score: number | null; normalized_score: number | null; confirmed: boolean; valid: boolean;
};

export type RiskSnapshot = Envelope & {
  entity_id: string; entity_type: 'link' | 'node'; t_monotonic_s: number; risk: number | null;
  last_alert_time: number | null; half_life_s: number | null; memory_mode: string; valid: boolean; stale: boolean;
};

export type RouteDecision = Envelope & {
  flow_id: string; direction: string; old_path: ContractPath | null; new_path: ContractPath;
  qos_cost: number | null; risk_cost: number | null; total_cost: number | null; old_total_cost: number | null;
  gain: number | null; snapshot_time_s: number; decision_time: number; reason: string; degraded: boolean; generation: number;
};

export type InstallResult = Envelope & {
  flow_id: string; generation: number; status: string; start_time: number; end_time: number;
  active_generation: number | null; active_paths: ContractPath | null; installed_switches: string[];
  verification_status: string; error_code: string | null; error_message: string | null; rollback_performed: boolean;
};

// config/topology.json (subset used by the UI)
export type TopologyConfig = {
  topology_id: string;
  hosts: { id: string; role: string; ipv4_cidr: string; mac: string; switch: string; switch_port: number }[];
  switches: { id: string; dpid: string; openflow: string }[];
  links: {
    link_id: string; kind: string;
    endpoints: { node: string; interface: string; port: number; dpid: string | null }[];
    directions: { arc_id: string; source: string; destination: string; capacity_bps: number; delay_ms: number }[];
  }[];
  paths: Record<'A' | 'B' | 'fixed', string[]>;
  monitored_arcs: string[];
  routing: { lambda_initial: number; gain_min: number; confirmation_windows: number; hold_s: number };
};
