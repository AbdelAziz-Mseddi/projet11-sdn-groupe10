import type { ContractPath, MetricSnapshot, TopologyConfig } from '../types/contracts';
import type { Branch } from '../types/dashboard';

export type Device = { id: string; kind: 'host' | 'switch'; role: string; address?: string; mac?: string; dpid?: string; ports: string[] };
export type Link = {
  id: string; kind: 'transit' | 'access'; source: string; target: string;
  capacityBps: number; delayMs: number; branch: Branch | null; onFixedPath: boolean; arcs: string[];
};

const ROLE_LABEL: Record<string, string> = { client: 'client', service: 'service', generateur: 'generator', recepteur: 'receiver' };

/** Devices and links straight from config/topology.json; nothing is invented. */
export function topologyModel(config: TopologyConfig): { devices: Device[]; links: Link[] } {
  const ports = new Map<string, string[]>();
  for (const link of config.links) {
    const [a, b] = link.endpoints;
    for (const [self, peer] of [[a, b], [b, a]]) {
      if (self.dpid === null) continue;
      const list = ports.get(self.node) ?? [];
      list.push(`p${self.port} · ${self.interface} → ${peer.node}`);
      ports.set(self.node, list);
    }
  }
  const devices: Device[] = [
    ...config.switches.map((sw) => ({ id: sw.id, kind: 'switch' as const, role: `Open vSwitch · OF ${sw.openflow}`, dpid: sw.dpid, ports: (ports.get(sw.id) ?? []).sort() })),
    ...config.hosts.map((host) => ({
      id: host.id, kind: 'host' as const, role: ROLE_LABEL[host.role] ?? host.role, address: host.ipv4_cidr, mac: host.mac,
      ports: [`eth0 → ${host.switch} p${host.switch_port}`],
    })),
  ];
  const onPath = (path: string[], x: string, y: string) => path.some((node, i) => (node === x && path[i + 1] === y) || (node === y && path[i + 1] === x));
  const links: Link[] = config.links.map((link) => {
    const [a, b] = link.endpoints.map((e) => e.node);
    const branch: Branch | null = onPath(config.paths.A, a, b) && !onPath(config.paths.B, a, b) ? 'A'
      : onPath(config.paths.B, a, b) && !onPath(config.paths.A, a, b) ? 'B' : null;
    return {
      id: link.link_id, kind: link.kind === 'transit' ? 'transit' : 'access', source: a, target: b,
      capacityBps: link.directions[0].capacity_bps, delayMs: link.directions[0].delay_ms,
      branch: link.kind === 'transit' ? branch : null, onFixedPath: onPath(config.paths.fixed, a, b),
      arcs: link.directions.map((d) => `${d.source}->${d.destination}`),
    };
  });
  return { devices, links };
}

export const branchOf = (path: ContractPath | null | undefined): Branch | null =>
  !path ? null : path.aller.includes('s2') ? 'A' : path.aller.includes('s3') ? 'B' : null;

export const pathText = (hops: string[] | undefined) => (hops ?? []).map((h) => h.toUpperCase()).join(' → ');
export const arcText = (entity: string) => entity.replace('->', ' → ').toUpperCase();

export const mbps = (bps: number | null | undefined) => (bps == null ? null : `${(bps / 1e6).toFixed(2)} Mbit/s`);
/** Rate with a unit that fits its size; used for paired differences, which can be a few bit/s. */
export function rate(bps: number | null | undefined): string | null {
  if (bps == null) return null;
  const size = Math.abs(bps);
  const [value, unit] = size >= 1e6 ? [bps / 1e6, 'Mbit/s'] : size >= 1e3 ? [bps / 1e3, 'kbit/s'] : [bps, 'bit/s'];
  const text = value.toFixed(size >= 1e6 ? 2 : 1);
  return `${Number(text) === 0 ? text.replace('-', '') : text} ${unit}`;
}
export const pct = (ratio: number | null | undefined) => (ratio == null ? null : `${(ratio * 100).toFixed(0)}%`);
export const ms = (value: number | null | undefined) => (value == null ? null : `${value.toFixed(1)} ms`);
export const num = (value: number | null | undefined, digits = 3) => (value == null ? null : value.toFixed(digits));
export const seconds = (t: number | null | undefined) => (t == null ? '—' : `t+${t.toFixed(1)} s`);

/** "valid", "link down", "invalid" … for display; never turns a missing value into zero. */
export function metricStatus(metric: MetricSnapshot | undefined): { label: string; tone: 'healthy' | 'warning' | 'critical' | 'neutral' } {
  if (!metric) return { label: 'no sample', tone: 'neutral' };
  if (metric.quality_flags.includes('link_down')) return { label: 'link down', tone: 'critical' };
  if (metric.valid) return { label: 'valid', tone: 'healthy' };
  return { label: metric.quality_flags[0]?.replace(/_/g, ' ') ?? 'invalid', tone: 'warning' };
}

export const REASON_LABEL: Record<string, string> = {
  INIT: 'Initial route', RECOVERY: 'Recovery after outage', PHYS_FAILURE: 'Physical link failure',
  STALE_FALLBACK: 'Failure with stale measurements', OPTIM_GAIN: 'Cost gain above threshold', NO_PATH: 'No usable path',
};
