import type { AppDataProvider } from './provider';

/** Integration seam only: no HTTP endpoints are defined by the repository yet. */
export class ApiProvider implements AppDataProvider {
  readonly mode = 'api' as const;
  constructor(readonly baseUrl: string) {}
  private pending<T>(): T { throw new Error(`Backend integration pending: no API contract exists at ${this.baseUrl}`); }
  getTopology() { return this.pending<ReturnType<AppDataProvider['getTopology']>>(); }
  getMeasurements() { return this.pending<ReturnType<AppDataProvider['getMeasurements']>>(); }
  getAnomalies() { return this.pending<ReturnType<AppDataProvider['getAnomalies']>>(); }
  getRisk() { return this.pending<ReturnType<AppDataProvider['getRisk']>>(); }
  getRouteDecision() { return this.pending<ReturnType<AppDataProvider['getRouteDecision']>>(); }
  getFlowRules() { return this.pending<ReturnType<AppDataProvider['getFlowRules']>>(); }
  getEvents() { return this.pending<ReturnType<AppDataProvider['getEvents']>>(); }
  getCampaignStatus() { return this.pending<ReturnType<AppDataProvider['getCampaignStatus']>>(); }
}
