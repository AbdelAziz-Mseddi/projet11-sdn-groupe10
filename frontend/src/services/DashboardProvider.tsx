import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { bundledCampaign, bundledTopology, simulationState } from '../data/simulation';
import type { TopologyConfig } from '../types/contracts';
import type { CampaignState, DashboardHealth, DashboardState } from '../types/dashboard';

/** HTTP contract version this build understands (contracts/DashboardState.schema.json …). */
export const API_VERSION = 'dashboard-1.0';
const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');
const LIVE_POLL_MS = 2000;
const REPLAY_TICK_MS = 500;
/** Within one collector window of the end counts as the end, so Play restarts the run. */
const REPLAY_END_TOLERANCE_S = 2;
export const REPLAY_SPEEDS = [1, 5, 10, 30] as const;

type Replay = { playing: boolean; setPlaying: (value: boolean) => void; seek: (t: number) => void; speed: number; setSpeed: (value: number) => void };

type DashboardContext = {
  state: DashboardState;
  topology: TopologyConfig;
  campaign: CampaignState;
  connected: boolean;
  error: string | null;
  replay: Replay | null;
  retry: () => void;
};

const Context = createContext<DashboardContext | null>(null);

async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { signal, headers: { Accept: 'application/json' } });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  if (!(response.headers.get('content-type') ?? '').includes('application/json')) throw new Error(`${path}: not a JSON response`);
  return response.json() as Promise<T>;
}

export function DashboardProvider({ children }: { children: ReactNode }) {
  const fallback = useMemo(simulationState, []);
  const [state, setState] = useState<DashboardState>(fallback);
  const [topology, setTopology] = useState<TopologyConfig>(bundledTopology);
  const [campaign, setCampaign] = useState<CampaignState>(() => bundledCampaign());
  const [mode, setMode] = useState<'probing' | 'simulation' | 'replay' | 'live'>('probing');
  const [error, setError] = useState<string | null>(null);
  const [cursor, setCursor] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<number>(5);
  const started = useRef(false);
  const [attempt, setAttempt] = useState(0);
  const bounds = useRef<{ min: number; max: number } | null>(null);

  // 1. Detect the bridge; fall back to simulation if it is not running.
  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        const health = await getJson<DashboardHealth>('/api/health', controller.signal);
        if (health.schema_version !== API_VERSION) {
          throw new Error(`Bridge speaks ${health.schema_version ?? 'an unknown version'}, this dashboard expects ${API_VERSION}`);
        }
        const [topo, camp] = await Promise.all([
          getJson<TopologyConfig>('/api/topology', controller.signal),
          getJson<CampaignState>('/api/campaign', controller.signal),
        ]);
        setTopology(topo); setCampaign(camp); setError(null); setMode(health.mode);
      } catch (reason) {
        if (controller.signal.aborted) return;
        setError(reason instanceof Error ? reason.message : String(reason));
        setState(fallback); setMode('simulation');
      }
    })();
    return () => controller.abort();
  }, [attempt, fallback]);

  // 2. Fetch state: polling in live mode, on cursor change in replay mode.
  const load = useCallback(async (signal: AbortSignal, t: number | null) => {
    try {
      const next = await getJson<DashboardState>(t === null ? '/api/state' : `/api/state?t=${t.toFixed(3)}`, signal);
      const { t_min_s, t_max_s } = next.source;
      if (t_min_s !== null && t_max_s !== null) bounds.current = { min: t_min_s, max: t_max_s };
      if (next.mode === 'replay' && !started.current && t_min_s !== null) {
        // Open a replay at the start of the run and play it, rather than on its final (torn-down) window.
        started.current = true; setCursor(t_min_s); setPlaying(true); return;
      }
      setState(next); setError(null);
    } catch (reason) {
      if (!signal.aborted) setError(reason instanceof Error ? reason.message : String(reason));
    }
  }, []);

  useEffect(() => {
    if (mode !== 'live') return;
    const controller = new AbortController();
    load(controller.signal, null);
    const timer = window.setInterval(() => load(controller.signal, null), LIVE_POLL_MS);
    return () => { controller.abort(); window.clearInterval(timer); };
  }, [mode, load]);

  useEffect(() => {
    if (mode !== 'replay') return;
    const controller = new AbortController();
    load(controller.signal, cursor);
    return () => controller.abort();
  }, [mode, cursor, load]);

  useEffect(() => {
    if (mode !== 'replay' || !playing) return;
    const timer = window.setInterval(() => {
      const range = bounds.current; if (!range) return;
      setCursor((t) => {
        const next = (t ?? range.min) + speed * REPLAY_TICK_MS / 1000;
        if (next >= range.max) { setPlaying(false); return range.max; }
        return next;
      });
    }, REPLAY_TICK_MS);
    return () => window.clearInterval(timer);
  }, [mode, playing, speed]);

  const replay = useMemo<Replay | null>(() => mode === 'replay'
    ? { playing, setPlaying: (value) => { if (value && bounds.current && (cursor ?? bounds.current.max) >= bounds.current.max - REPLAY_END_TOLERANCE_S) setCursor(bounds.current.min); setPlaying(value); }, seek: (t) => setCursor(t), speed, setSpeed }
    : null, [mode, playing, cursor, speed]);

  const value = useMemo<DashboardContext>(() => ({
    state, topology, campaign, connected: mode === 'replay' || mode === 'live', error, replay,
    retry: () => setAttempt((n) => n + 1),
  }), [state, topology, campaign, mode, error, replay]);

  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useDashboard(): DashboardContext {
  const value = useContext(Context);
  if (!value) throw new Error('useDashboard must be used inside <DashboardProvider>');
  return value;
}
