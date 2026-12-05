import { useQuery } from "@tanstack/react-query";
import type { AppConfig, EdgeReadings, FlowCollection, Forecast, Registry, ScenarioPayload, ScenarioSummary, TankDetail } from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json", ...(init?.headers ?? {}) }, ...init });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* keep generic message */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export function postJson<T>(path: string, body: unknown): Promise<T> {
  return getJson<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

const STATIC = { staleTime: Infinity, gcTime: Infinity } as const;
/** Live mode data is rebuilt at most every few hours; anything older than this is fetched again. */
export const LIVE_STALE_MS = 10 * 60_000;

export const useConfig = () => useQuery({ queryKey: ["config"], queryFn: () => getJson<AppConfig>("/api/config"), ...STATIC });
export const useRegistry = () => useQuery({ queryKey: ["registry"], queryFn: () => getJson<Registry>("/api/registry"), ...STATIC });
export const useGeometry = () =>
  useQuery({ queryKey: ["geometry"], queryFn: () => getJson<GeoJSON.FeatureCollection>("/api/geometry"), ...STATIC });
export const useFlows = () => useQuery({ queryKey: ["flows"], queryFn: () => getJson<FlowCollection>("/api/flows"), ...STATIC });
/** The replays never change; Live mode appears a little after the server starts and is refreshed every few hours. */
export const useScenarios = () =>
  useQuery({
    queryKey: ["scenarios"],
    queryFn: () => getJson<{ scenarios: ScenarioSummary[] }>("/api/scenarios").then((r) => r.scenarios),
    staleTime: 5 * 60_000,
    refetchInterval: (q) => (q.state.data?.some((s) => s.key === "live") ? 15 * 60_000 : 20_000),
  });
export const useScenario = (key: string) =>
  useQuery({
    queryKey: ["scenario", key],
    queryFn: () => getJson<ScenarioPayload>(`/api/scenarios/${key}`),
    // Live mode: retried quickly while the server builds it (2, 4, 8, 15 s), then refreshed every 15 minutes
    ...(key === "live"
      ? { staleTime: LIVE_STALE_MS, refetchInterval: 15 * 60_000, retry: 4, retryDelay: (n: number) => Math.min(15_000, 2_000 * 2 ** n) }
      : STATIC),
  });
export const useTank = (id: string | null, scenario: string) =>
  useQuery({
    queryKey: ["tank", id, scenario],
    queryFn: () => getJson<TankDetail>(`/api/tanks/${id}?scenario=${scenario}`),
    enabled: Boolean(id),
    staleTime: scenario === "live" ? LIVE_STALE_MS : Infinity, // replays never change; Live mode does
  });
export const useForecast = (enabled: boolean) =>
  useQuery({
    queryKey: ["forecast"],
    queryFn: () => getJson<Forecast>("/api/forecast"),
    enabled,
    staleTime: 15 * 60 * 1000,
    retry: 1,
  });

// ---- AI, approvals and lab ----------------------------------------------------------------------------

export interface AiStatus {
  available: boolean;
  daily_cap: number;
  calls: number;
  cached: number;
  ok: number;
  errors: number;
  last_error: string | null;
  last_ok_utc: string | null;
  by_model: Record<string, { ok: number; errors: number; last_ms: number | null }>;
}

export interface Health {
  status: string;
  version: string;
  tanks: number;
  cascades: number;
  data_fingerprint: string;
  earth_engine_data: boolean;
  satellite_data: boolean;
  integrations: Record<string, boolean | string>;
  agents: { copilot: string | null; a2a_card: string | null; mcp: string | null };
  models: Record<string, string>;
}

export interface Approval {
  scenario: string;
  cascade_id: string;
  name: string;
  role: string;
  note: string;
  at_utc: string;
  data_fingerprint: string;
}

export interface Explanation {
  text: string;
  model: string;
  source: string;
  lexical_audit_passed: boolean;
}

export type CascadeFacts = Record<string, unknown> & { cascade: string; tanks: number; solver_status: string };

export const useHealth = () => useQuery({ queryKey: ["health"], queryFn: () => getJson<Health>("/api/health"), staleTime: 60_000 });
export const useAiStatus = () =>
  useQuery({ queryKey: ["ai-status"], queryFn: () => getJson<AiStatus>("/api/ai/status"), refetchInterval: 15_000 });
export const useApprovals = (scenario: string) =>
  useQuery({
    queryKey: ["approvals", scenario],
    queryFn: () => getJson<{ approvals: Approval[]; storage: string }>(`/api/approvals?scenario=${scenario}`),
  });
export const useCascadeFacts = (scenario: string, cascadeId: string | null) =>
  useQuery({
    queryKey: ["cascade-facts", scenario, cascadeId],
    queryFn: () => getJson<CascadeFacts>(`/api/scenarios/${scenario}/cascades/${cascadeId}`),
    enabled: Boolean(cascadeId),
    staleTime: scenario === "live" ? LIVE_STALE_MS : Infinity,
  });

/** Signed sensor readings (ESP32 node or simulator), polled while a screen that shows them is open. */
export const useEdgeReadings = (enabled = true) =>
  useQuery({
    queryKey: ["edge-readings"],
    queryFn: () => getJson<EdgeReadings>("/api/edge/readings?limit=200"),
    enabled,
    refetchInterval: 4000,
    refetchIntervalInBackground: false,
  });

/** Sensors heard from in the last `minutes` (by server receive time, else device time). */
export function liveSensors(data: EdgeReadings | undefined, minutes = 10) {
  if (!data) return [];
  const now = Date.parse(data.server_utc);
  return data.tanks.filter((s) => {
    const at = s.latest.received_utc ? Date.parse(s.latest.received_utc) : s.latest.ts_epoch_ms;
    return now - at < minutes * 60_000;
  });
}
