import type { Anomaly, Device, FlowRule, Link, Measurement, OperationalEvent, RiskSnapshot, RouteDecision } from '../types/network';

export interface AppDataProvider {
  readonly mode: 'simulation' | 'api';
  getTopology(): { devices: Device[]; links: Link[] };
  getMeasurements(): Measurement[];
  getAnomalies(): Anomaly[];
  getRisk(): RiskSnapshot;
  getRouteDecision(): RouteDecision;
  getFlowRules(): FlowRule[];
  getEvents(): OperationalEvent[];
  getCampaignStatus(): { planned: number; completed: number; campaigns: { id: string; purpose: string; uniqueTrials: number; variants: string }[] };
}
