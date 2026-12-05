import { useQuery } from "@tanstack/react-query";
import type { AppConfig, Forecast, Registry, ScenarioPayload, ScenarioSummary, TankDetail } from "./types";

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

export const useConfig = () => useQuery({ queryKey: ["config"], queryFn: () => getJson<AppConfig>("/api/config"), ...STATIC });
export const useRegistry = () => useQuery({ queryKey: ["registry"], queryFn: () => getJson<Registry>("/api/registry"), ...STATIC });
export const useGeometry = () =>
  useQuery({ queryKey: ["geometry"], queryFn: () => getJson<GeoJSON.FeatureCollection>("/api/geometry"), ...STATIC });
export const useScenarios = () =>
  useQuery({
    queryKey: ["scenarios"],
    queryFn: () => getJson<{ scenarios: ScenarioSummary[] }>("/api/scenarios").then((r) => r.scenarios),
    ...STATIC,
  });
export const useScenario = (key: string) =>
  useQuery({ queryKey: ["scenario", key], queryFn: () => getJson<ScenarioPayload>(`/api/scenarios/${key}`), ...STATIC });
export const useTank = (id: string | null, scenario: string) =>
  useQuery({
    queryKey: ["tank", id, scenario],
    queryFn: () => getJson<TankDetail>(`/api/tanks/${id}?scenario=${scenario}`),
    enabled: Boolean(id),
    staleTime: Infinity,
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
    staleTime: Infinity,
  });
