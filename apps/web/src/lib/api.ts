import type {
  AlertBriefing,
  AlertLang,
  CascadeSnapshot,
  CounterfactualProof,
  DemGridData,
  FailureModeEvent,
  SeepageRubricResult,
  TankId,
} from "./types";

async function apiJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    ...init,
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`HTTP ${res.status}: ${body.slice(0, 240)}`);
  }
  return (await res.json()) as T;
}

export const ellangaApi = {
  getHealth: () => apiJson<Record<string, unknown>>("/api/health"),
  getSnapshot: (workspaceId = "thirappane-default") =>
    apiJson<CascadeSnapshot>(`/api/snapshot?workspace_id=${encodeURIComponent(workspaceId)}`),
  loadScenario: (scenarioKey: string, workspaceId = "thirappane-default") =>
    apiJson<CascadeSnapshot>(
      `/api/scenarios/${encodeURIComponent(scenarioKey)}?workspace_id=${encodeURIComponent(workspaceId)}`,
      { method: "POST" }
    ),
  stepClock: (hours: number, workspaceId = "thirappane-default") =>
    apiJson<CascadeSnapshot>("/api/clock/step", {
      method: "POST",
      body: JSON.stringify({ hours, workspace_id: workspaceId }),
    }),
  runNegotiation: (availableCrews = 2, workspaceId = "thirappane-default") =>
    apiJson<CascadeSnapshot>("/api/negotiate", {
      method: "POST",
      body: JSON.stringify({ available_crews: availableCrews, workspace_id: workspaceId }),
    }),
  approveHitl: (approvedBy: string, workspaceId = "thirappane-default") =>
    apiJson<CascadeSnapshot>("/api/hitl/approve", {
      method: "POST",
      body: JSON.stringify({ approved_by: approvedBy, workspace_id: workspaceId }),
    }),
  proveCounterfactual: (tankId: TankId, forceNotch: number, workspaceId = "thirappane-default") =>
    apiJson<CounterfactualProof>("/api/counterfactual", {
      method: "POST",
      body: JSON.stringify({ tank_id: tankId, force_notch: forceNotch, workspace_id: workspaceId }),
    }),
  computeSluiceProof: (tankId: TankId, stormRainMm24h = 300) =>
    apiJson<Record<string, unknown>>("/api/physics/sluice-proof", {
      method: "POST",
      body: JSON.stringify({ tank_id: tankId, storm_rain_mm_24h: stormRainMm24h }),
    }),
  submitSeepageReport: (payload: {
    tank_id: TankId;
    transcript: string;
    image_b64?: string | null;
    image_mime?: string;
    workspace_id?: string;
  }) =>
    apiJson<{ rubric: SeepageRubricResult; snapshot: CascadeSnapshot; trace_id: string }>("/api/voice/seepage", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  mintLiveToken: (lang: AlertLang, tankId: TankId) =>
    apiJson<Record<string, unknown>>("/api/voice/ephemeral-token", {
      method: "POST",
      body: JSON.stringify({ lang, tank_id: tankId }),
    }),
  generateAlert: (tankId: TankId, lang: AlertLang, synthesizeAudio = false, workspaceId = "thirappane-default") =>
    apiJson<AlertBriefing>("/api/alerts/generate", {
      method: "POST",
      body: JSON.stringify({
        tank_id: tankId,
        lang,
        synthesize_audio: synthesizeAudio,
        workspace_id: workspaceId,
      }),
    }),
  getPrebuiltAlerts: () =>
    apiJson<{ count: number; alerts: Record<string, AlertBriefing> }>("/api/alerts/prebuilt"),
  auditAlertText: (text: string, lang: AlertLang) =>
    apiJson<Record<string, unknown>>("/api/alerts/audit-text", {
      method: "POST",
      body: JSON.stringify({ text, lang }),
    }),
  simulateEdgePulse: (payload: {
    tank_id: TankId;
    level_delta_m?: number;
    rainfall_mm_hr?: number;
    toe_moisture_pct?: number;
    workspace_id?: string;
  }) =>
    apiJson<Record<string, unknown>>("/api/edge/simulate-pulse", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  injectFm01Blackout: (tankId: TankId, workspaceId = "thirappane-default") =>
    apiJson<{ event: FailureModeEvent; snapshot: CascadeSnapshot }>("/api/faults/fm01-blackout", {
      method: "POST",
      body: JSON.stringify({ tank_id: tankId, workspace_id: workspaceId }),
    }),
  injectFm02Prompt: (prompt: string, tankId: TankId = "meegassegama", workspaceId = "thirappane-default") =>
    apiJson<{ safe: boolean; reason: string; matched_rules: string[]; event: FailureModeEvent | null; snapshot: CascadeSnapshot }>(
      "/api/faults/fm02-injection",
      { method: "POST", body: JSON.stringify({ prompt, tank_id: tankId, workspace_id: workspaceId }) }
    ),
  injectFm02Byzantine: (tankId: TankId, spoofedLevelM: number, workspaceId = "thirappane-default") =>
    apiJson<{ quarantined: boolean; event: FailureModeEvent | null; snapshot: CascadeSnapshot }>(
      "/api/faults/fm02-byzantine",
      { method: "POST", body: JSON.stringify({ tank_id: tankId, spoofed_level_m: spoofedLevelM, workspace_id: workspaceId }) }
    ),
  injectFm03SplitBrain: (tankId: TankId = "thirappane", workspaceId = "thirappane-default") =>
    apiJson<{ resolution: Record<string, unknown>; snapshot: CascadeSnapshot }>("/api/faults/fm03-split-brain", {
      method: "POST",
      body: JSON.stringify({ tank_id: tankId, workspace_id: workspaceId }),
    }),
  injectFm04Unacked: (tankId: TankId = "meegassegama", lang: AlertLang = "ta", workspaceId = "thirappane-default") =>
    apiJson<{ escalation: Record<string, unknown>; snapshot: CascadeSnapshot }>("/api/faults/fm04-unacked-alert", {
      method: "POST",
      body: JSON.stringify({ tank_id: tankId, lang, workspace_id: workspaceId }),
    }),
  toggleOffline: (offline: boolean, workspaceId = "thirappane-default") =>
    apiJson<{ snapshot: CascadeSnapshot; offline_gateway: Record<string, unknown> | null }>("/api/offline/toggle", {
      method: "POST",
      body: JSON.stringify({ offline, workspace_id: workspaceId }),
    }),
  getA2aCards: () => apiJson<{ count: number; cards: Record<string, unknown>[] }>("/api/a2a/cards"),
  getMcpTools: () => apiJson<{ server: string; count: number; tools: Record<string, unknown>[] }>("/api/mcp/tools"),
  getAuditLogs: (workspaceId = "thirappane-default") =>
    apiJson<{ count: number; logs: Record<string, unknown>[] }>(
      `/api/audit-logs?workspace_id=${encodeURIComponent(workspaceId)}&limit=30`
    ),
  getDemGrid: () => apiJson<DemGridData>("/api/geo/dem"),
  getEvalsReport: () => apiJson<Record<string, unknown>>("/api/evals/report"),
};

export function subscribeCascadeStream(
  workspaceId: string,
  onSnapshot: (snap: CascadeSnapshot) => void,
  onStatus?: (connected: boolean) => void
): () => void {
  const es = new EventSource(`/api/stream?workspace_id=${encodeURIComponent(workspaceId)}`);
  es.addEventListener("snapshot", (ev) => {
    try {
      const parsed = JSON.parse((ev as MessageEvent).data) as CascadeSnapshot;
      onSnapshot(parsed);
      onStatus?.(true);
    } catch {
      // ignore malformed keep-alive
    }
  });
  es.onerror = () => onStatus?.(false);
  return () => es.close();
}
