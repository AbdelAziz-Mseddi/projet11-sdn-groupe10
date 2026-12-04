import { Activity, Clock3, FlaskConical, Gauge, GitBranch, LayoutDashboard, Network, ShieldAlert, Waypoints } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

export const pages = ['Overview', 'Network Topology', 'Telemetry', 'Anomaly Detection', 'Risk Intelligence', 'Adaptive Routing', 'Flow Management', 'Experiment Campaigns', 'Event History'] as const;
export type PageId = (typeof pages)[number];

export const navigation: { id: PageId; label: string; icon: LucideIcon }[] = [
  { id: 'Overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'Network Topology', label: 'Network Topology', icon: Network },
  { id: 'Telemetry', label: 'Telemetry', icon: Activity },
  { id: 'Anomaly Detection', label: 'Anomaly Detection', icon: ShieldAlert },
  { id: 'Risk Intelligence', label: 'Risk Intelligence', icon: Gauge },
  { id: 'Adaptive Routing', label: 'Adaptive Routing', icon: GitBranch },
  { id: 'Flow Management', label: 'Flow Management', icon: Waypoints },
  { id: 'Experiment Campaigns', label: 'Experiment Campaigns', icon: FlaskConical },
  { id: 'Event History', label: 'Event History', icon: Clock3 },
];
