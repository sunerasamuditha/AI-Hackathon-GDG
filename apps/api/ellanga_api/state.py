"""Workspace-isolated CascadeStore, SSE pub/sub, and SQLite WAL / optional Firestore persistence.

Manages isolated `workspace_id` digital-twin sessions (default `"thirappane-default"`),
loads real Thirappane specs, real Sentinel-1C/1D SAR observations
(`pipeline/geo/data/thirappane_sar_observations.json`), and verified Cyclone Ditwah ERA5
rainfall (`pipeline/geo/data/ditwah_nov2025_thirappane.json`).
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from ellanga_contracts.models import (
    AlertBriefing,
    CascadeOptimizationResult,
    CascadeSnapshot,
    FailureModeEvent,
    NegotiationRound,
    RegimeMode,
    SarObservation,
    SeepageRubricResult,
    SignedEdgeTelemetry,
    TankDynamicState,
    TankId,
    TankStaticSpec,
)
from ellanga_hydrology import (
    THIRAPPANE_TANKS,
    TOPOLOGICAL_ORDER,
    CascadeHydrologyEngine,
    ScenarioDefinition,
    ScenarioKey,
    build_tank_state,
    get_tank_specs_ordered,
    level_m_to_storage_m3,
    load_scenario,
)
from ellanga_optimizer import CascadeOptimizer

from ellanga_api.agents.cascade_mesh import CascadeNegotiationEngine
from ellanga_api.config import Settings, find_repo_root, format_span_trace_id, get_settings, get_tracer
from ellanga_api.security import (
    AlertEscalationResult,
    ModelArmorGuard,
    PromptGuardResult,
    ReliabilityGuardEngine,
    SafetyPolicy,
    SplitBrainResolution,
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _peak_24h_rain_mm(series: list[float], start_idx: int = 0) -> float:
    if not series:
        return 0.0
    remaining = series[start_idx:] if start_idx < len(series) else series[-24:]
    if len(remaining) <= 24:
        return round(sum(remaining), 2)
    window = sum(remaining[:24])
    best = window
    for idx in range(24, len(remaining)):
        window += remaining[idx] - remaining[idx - 24]
        if window > best:
            best = window
    return round(best, 2)


def load_real_sar_observations() -> list[SarObservation]:
    """Load real Sentinel-1C/1D SAR observations from `pipeline/geo/data/thirappane_sar_observations.json`."""
    path = find_repo_root() / "pipeline" / "geo" / "data" / "thirappane_sar_observations.json"
    if not path.is_file():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw = payload.get("observations", [])
    return [SarObservation.model_validate(item) for item in raw]


def load_ditwah_metadata() -> dict[str, Any]:
    """Load real Open-Meteo ERA5 Cyclone Ditwah metadata from `ditwah_nov2025_thirappane.json`."""
    path = find_repo_root() / "pipeline" / "geo" / "data" / "ditwah_nov2025_thirappane.json"
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {
        "scenario_id": payload.get("scenario_id", "cyclone_ditwah_nov2025"),
        "title": payload.get("title", ""),
        "provenance": payload.get("provenance", {}),
        "summary": payload.get("summary", {}),
    }


def _select_scenario_sar_observations(
    scenario: ScenarioDefinition,
    all_real_sar: list[SarObservation],
) -> list[SarObservation]:
    """Pick the regime-matched real SAR pass per tank, falling back to scenario defaults."""
    if not all_real_sar:
        return list(scenario.sar_observations)

    selected: list[SarObservation] = []
    for tid in TOPOLOGICAL_ORDER:
        matches = [obs for obs in all_real_sar if obs.tank_id == tid]
        if not matches:
            fallback = next((o for o in scenario.sar_observations if o.tank_id == tid), None)
            if fallback is not None:
                selected.append(fallback)
            continue
        matches.sort(key=lambda o: o.pass_iso)
        if scenario.regime == "yala_drought":
            # Peak Yala 2026 drought pass (Sep 2026)
            yala_passes = [o for o in matches if o.pass_iso.startswith("2026-09")]
            selected.append(yala_passes[0] if yala_passes else matches[-1])
        else:
            # Post-Cyclone Ditwah / Maha wet-season pass (Dec 2025)
            maha_passes = [o for o in matches if o.pass_iso.startswith("2025-")]
            selected.append(maha_passes[0] if maha_passes else matches[0])
    return selected


class AuditRepository:
    """Local SQLite WAL audit log + optional GCP Firestore adapter."""

    def __init__(self, sqlite_path: Path, settings: Settings) -> None:
        self.sqlite_path = sqlite_path
        self.settings = settings
        self._lock = threading.Lock()
        self._firestore_client: Any | None = None
        self._init_sqlite()
        self._init_optional_firestore()

    def _init_sqlite(self) -> None:
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, sqlite3.connect(self.sqlite_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    workspace_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    trace_id TEXT NOT NULL,
                    timestamp_iso TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_audit_workspace_ts
                ON audit_logs (workspace_id, id DESC)
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workspace_snapshots (
                    workspace_id TEXT PRIMARY KEY,
                    updated_at_iso TEXT NOT NULL,
                    snapshot_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _init_optional_firestore(self) -> None:
        if not (self.settings.enable_gcp_firestore and self.settings.has_gcp_project):
            return
        try:
            from google.cloud import firestore  # type: ignore[import-not-found]

            self._firestore_client = firestore.Client(project=self.settings.gcp_project_id)
        except Exception:
            self._firestore_client = None

    def append_audit(
        self,
        *,
        workspace_id: str,
        event_type: str,
        actor: str,
        trace_id: str,
        payload: dict[str, Any],
        timestamp_iso: str | None = None,
    ) -> None:
        ts = timestamp_iso or _utc_now_iso()
        payload_json = json.dumps(payload, default=str)
        with self._lock, sqlite3.connect(self.sqlite_path) as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (
                    workspace_id, event_type, actor, trace_id, timestamp_iso, payload_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (workspace_id, event_type, actor, trace_id, ts, payload_json),
            )
            conn.commit()

        if self._firestore_client is not None:
            try:
                (
                    self._firestore_client.collection("ellanga_workspaces")
                    .document(workspace_id)
                    .collection("audit_logs")
                    .add(
                        {
                            "event_type": event_type,
                            "actor": actor,
                            "trace_id": trace_id,
                            "timestamp_iso": ts,
                            "payload": payload,
                        }
                    )
                )
            except Exception:
                pass

    def save_snapshot(self, snapshot: CascadeSnapshot) -> None:
        ts = _utc_now_iso()
        snap_json = snapshot.model_dump_json()
        with self._lock, sqlite3.connect(self.sqlite_path) as conn:
            conn.execute(
                """
                INSERT INTO workspace_snapshots (workspace_id, updated_at_iso, snapshot_json)
                VALUES (?, ?, ?)
                ON CONFLICT(workspace_id) DO UPDATE SET
                    updated_at_iso = excluded.updated_at_iso,
                    snapshot_json = excluded.snapshot_json
                """,
                (snapshot.workspace_id, ts, snap_json),
            )
            conn.commit()

        if self._firestore_client is not None:
            try:
                (
                    self._firestore_client.collection("ellanga_workspaces")
                    .document(snapshot.workspace_id)
                    .set({"updated_at_iso": ts, "snapshot": snapshot.model_dump()})
                )
            except Exception:
                pass

    def list_audit_logs(self, workspace_id: str, limit: int = 50) -> list[dict[str, Any]]:
        safe_limit = max(1, min(500, int(limit)))
        with self._lock, sqlite3.connect(self.sqlite_path) as conn:
            rows = conn.execute(
                """
                SELECT id, workspace_id, event_type, actor, trace_id, timestamp_iso, payload_json
                FROM audit_logs
                WHERE workspace_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (workspace_id, safe_limit),
            ).fetchall()
        return [
            {
                "id": row[0],
                "workspace_id": row[1],
                "event_type": row[2],
                "actor": row[3],
                "trace_id": row[4],
                "timestamp_iso": row[5],
                "payload": json.loads(row[6]),
            }
            for row in rows
        ]

    def journal_mode(self) -> str:
        with self._lock, sqlite3.connect(self.sqlite_path) as conn:
            row = conn.execute("PRAGMA journal_mode;").fetchone()
            return str(row[0]) if row else ""


@dataclass
class _WorkspaceRuntime:
    workspace_id: str
    scenario: ScenarioDefinition
    virtual_clock_iso: str
    regime: RegimeMode
    hour_cursor: int
    offline_mode_simulated: bool
    tanks_static: list[TankStaticSpec]
    tanks_state: dict[TankId, TankDynamicState]
    sar_observations: list[SarObservation]
    negotiation_rounds: list[NegotiationRound] = field(default_factory=list)
    optimization: CascadeOptimizationResult | None = None
    recent_seepage_reports: list[SeepageRubricResult] = field(default_factory=list)
    failure_mode_events: list[FailureModeEvent] = field(default_factory=list)
    alerts: list[AlertBriefing] = field(default_factory=list)
    active_trace_ids: list[str] = field(default_factory=list)
    subscribers: list[tuple[asyncio.AbstractEventLoop | None, asyncio.Queue[CascadeSnapshot]]] = field(
        default_factory=list
    )

    def to_snapshot(self) -> CascadeSnapshot:
        ordered_states = [self.tanks_state[tid] for tid in TOPOLOGICAL_ORDER if tid in self.tanks_state]
        return CascadeSnapshot(
            workspace_id=self.workspace_id,
            virtual_clock_iso=self.virtual_clock_iso,
            regime=self.regime,
            scenario_name=self.scenario.key,
            offline_mode_simulated=self.offline_mode_simulated,
            tanks_static=list(self.tanks_static),
            tanks_state=ordered_states,
            sar_observations=list(self.sar_observations),
            negotiation_rounds=list(self.negotiation_rounds),
            optimization=self.optimization,
            recent_seepage_reports=list(self.recent_seepage_reports[-20:]),
            failure_mode_events=list(self.failure_mode_events[-50:]),
            alerts=list(self.alerts[-50:]),
            active_trace_ids=list(self.active_trace_ids[-30:]),
        )


class CascadeStore:
    """Authoritative in-memory + SQLite WAL workspace store driving all Ellanga REST & SSE endpoints."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        sqlite_path: Path | None = None,
        default_scenario: ScenarioKey = "cyclone_ditwah_72h",
    ) -> None:
        self.settings = settings or get_settings()
        self.default_scenario = default_scenario
        self.tracer = get_tracer("ellanga.state.store")
        self.hydrology = CascadeHydrologyEngine()
        self.optimizer = CascadeOptimizer()
        self.negotiation_engine = CascadeNegotiationEngine(settings=self.settings)
        self.model_armor = ModelArmorGuard(settings=self.settings)
        self.reliability_guards = ReliabilityGuardEngine()
        self.real_sar_observations = load_real_sar_observations()
        self.ditwah_metadata = load_ditwah_metadata()
        self.audit_repo = AuditRepository(
            sqlite_path or self.settings.resolved_sqlite_path,
            self.settings,
        )
        self._lock = threading.RLock()
        self._workspaces: dict[str, _WorkspaceRuntime] = {}

    def _create_workspace(
        self,
        workspace_id: str,
        scenario_key: ScenarioKey | str,
    ) -> _WorkspaceRuntime:
        scenario = load_scenario(scenario_key)
        sar_obs = _select_scenario_sar_observations(scenario, self.real_sar_observations)
        sar_by_tank = {o.tank_id: o for o in sar_obs}
        initial_states: dict[TankId, TankDynamicState] = {}
        for tid in TOPOLOGICAL_ORDER:
            st = scenario.initial_states[tid]
            obs = sar_by_tank.get(tid)
            if obs is not None:
                st = st.model_copy(
                    update={
                        "sar_last_pass_iso": obs.pass_iso,
                        "sar_uncertainty_pct": obs.uncertainty_pct,
                    }
                )
            initial_states[tid] = st

        return _WorkspaceRuntime(
            workspace_id=workspace_id,
            scenario=scenario,
            virtual_clock_iso=scenario.start_iso,
            regime=scenario.regime,
            hour_cursor=0,
            offline_mode_simulated=False,
            tanks_static=get_tank_specs_ordered(),
            tanks_state=initial_states,
            sar_observations=sar_obs,
        )

    def _get_or_init_ws(self, workspace_id: str = "thirappane-default") -> _WorkspaceRuntime:
        ws_id = workspace_id.strip() or "thirappane-default"
        with self._lock:
            ws = self._workspaces.get(ws_id)
            if ws is None:
                ws = self._create_workspace(ws_id, self.default_scenario)
                self._workspaces[ws_id] = ws
                self.audit_repo.save_snapshot(ws.to_snapshot())
            return ws

    def _record_trace(self, ws: _WorkspaceRuntime, trace_id: str) -> None:
        if trace_id and trace_id not in ws.active_trace_ids:
            ws.active_trace_ids.append(trace_id)
            if len(ws.active_trace_ids) > 30:
                ws.active_trace_ids = ws.active_trace_ids[-30:]

    def _publish(self, ws: _WorkspaceRuntime) -> CascadeSnapshot:
        snap = ws.to_snapshot()
        self.audit_repo.save_snapshot(snap)
        for loop, queue in list(ws.subscribers):
            def _push(q: asyncio.Queue[CascadeSnapshot] = queue, s: CascadeSnapshot = snap) -> None:
                if q.full():
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    q.put_nowait(s)
                except asyncio.QueueFull:
                    pass

            if loop is not None and loop.is_running():
                loop.call_soon_threadsafe(_push)
            else:
                _push()
        return snap

    def subscribe(self, workspace_id: str = "thirappane-default") -> asyncio.Queue[CascadeSnapshot]:
        """Register an async SSE subscriber queue for workspace snapshot updates."""
        ws = self._get_or_init_ws(workspace_id)
        queue: asyncio.Queue[CascadeSnapshot] = asyncio.Queue(maxsize=32)
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        with self._lock:
            ws.subscribers.append((loop, queue))
        return queue

    def unsubscribe(
        self,
        queue: asyncio.Queue[CascadeSnapshot],
        workspace_id: str = "thirappane-default",
    ) -> None:
        """Remove a previously registered async SSE subscriber queue."""
        ws = self._get_or_init_ws(workspace_id)
        with self._lock:
            ws.subscribers = [(lp, q) for (lp, q) in ws.subscribers if q is not queue]

    def get_snapshot(self, workspace_id: str = "thirappane-default") -> CascadeSnapshot:
        """Return the canonical `CascadeSnapshot` for `workspace_id`."""
        with self._lock:
            ws = self._get_or_init_ws(workspace_id)
            return ws.to_snapshot()

    def load_scenario(
        self,
        scenario_key: ScenarioKey | str,
        workspace_id: str = "thirappane-default",
    ) -> CascadeSnapshot:
        """Reset `workspace_id` cleanly onto one of the 3 verified Thirappane scenarios."""
        with self.tracer.start_as_current_span("ellanga.store.load_scenario") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.workspace_id", workspace_id)
            span.set_attribute("ellanga.scenario_key", str(scenario_key))
            ws_id = workspace_id.strip() or "thirappane-default"
            with self._lock:
                existing_subs = (
                    list(self._workspaces[ws_id].subscribers) if ws_id in self._workspaces else []
                )
                ws = self._create_workspace(ws_id, scenario_key)
                ws.subscribers = existing_subs
                self._record_trace(ws, trace_id)
                self._workspaces[ws_id] = ws
                self.audit_repo.append_audit(
                    workspace_id=ws_id,
                    event_type="scenario_loaded",
                    actor="system",
                    trace_id=trace_id,
                    payload={"scenario_key": ws.scenario.key, "regime": ws.regime},
                )
                return self._publish(ws)

    def step_hours(
        self,
        hours: int = 1,
        workspace_id: str = "thirappane-default",
        sluice_notches: dict[TankId, int] | None = None,
    ) -> CascadeSnapshot:
        """Advance the workspace virtual clock by `hours` using the deterministic IWMI RR-48 ODE."""
        step_count = max(1, min(72, int(hours)))
        with self.tracer.start_as_current_span("ellanga.store.step_hours") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.workspace_id", workspace_id)
            span.set_attribute("ellanga.step_hours", step_count)
            with self._lock:
                ws = self._get_or_init_ws(workspace_id)
                series = ws.scenario.rainfall_series_mm_hr
                rain_slice: list[float] = []
                for offset in range(step_count):
                    idx = ws.hour_cursor + offset
                    rain_slice.append(series[idx] if idx < len(series) else 0.0)

                if sluice_notches is not None:
                    active_notches: dict[TankId, int] = {
                        tid: int(sluice_notches.get(tid, ws.tanks_state[tid].sluice_notch))
                        for tid in TOPOLOGICAL_ORDER
                    }
                elif ws.optimization is not None and ws.optimization.hitl_status in (
                    "APPROVED",
                    "OVERRIDDEN",
                ):
                    active_notches = {
                        act.tank_id: act.recommended_notch for act in ws.optimization.actions
                    }
                else:
                    active_notches = {tid: ws.tanks_state[tid].sluice_notch for tid in TOPOLOGICAL_ORDER}

                sim = self.hydrology.run_horizon(
                    initial_states=ws.tanks_state,
                    rainfall_series_mm_hr=rain_slice,
                    sluice_notches_by_tank=active_notches,
                    regime=ws.regime,
                    dt_hours=1.0,
                    evap_mm_day=ws.scenario.evap_mm_day,
                )
                ws.tanks_state = dict(sim.final_states)
                ws.hour_cursor += step_count
                ws.virtual_clock_iso = sim.final_states[TOPOLOGICAL_ORDER[0]].timestamp_iso
                self._record_trace(ws, trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="virtual_clock_stepped",
                    actor="hydrology_ode",
                    trace_id=trace_id,
                    payload={
                        "hours": step_count,
                        "hour_cursor": ws.hour_cursor,
                        "virtual_clock_iso": ws.virtual_clock_iso,
                        "rain_mm_step": round(sum(rain_slice), 2),
                        "notches": active_notches,
                    },
                )
                return self._publish(ws)

    def apply_seepage_report(
        self,
        report: SeepageRubricResult,
        workspace_id: str = "thirappane-default",
    ) -> CascadeSnapshot:
        """Apply a calibrated `gemini-decision-1` bund seepage assessment and mutate fragility rho."""
        with self.tracer.start_as_current_span("ellanga.store.apply_seepage_report") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.tank_id", report.tank_id)
            with self._lock:
                ws = self._get_or_init_ws(workspace_id)
                spec = THIRAPPANE_TANKS[report.tank_id]
                cur = ws.tanks_state[report.tank_id]
                new_rho = round(max(cur.bund_fragility_rho, report.mutated_rho), 4)
                updated = build_tank_state(
                    spec=spec,
                    timestamp_iso=ws.virtual_clock_iso,
                    storage_m3=cur.storage_m3,
                    inflow_m3s=cur.inflow_m3s,
                    outflow_sluice_m3s=cur.outflow_sluice_m3s,
                    outflow_spill_m3s=cur.outflow_spill_m3s,
                    return_flow_in_m3s=cur.return_flow_in_m3s,
                    rainfall_mm_hr=cur.rainfall_mm_hr,
                    sluice_notch=cur.sluice_notch,
                    bund_fragility_rho=new_rho,
                    regime=ws.regime,
                    sar_last_pass_iso=cur.sar_last_pass_iso,
                    sar_uncertainty_pct=cur.sar_uncertainty_pct,
                    telemetry_source=cur.telemetry_source,
                    trust_score=cur.trust_score,
                    degraded_mode=cur.degraded_mode,
                )
                ws.tanks_state[report.tank_id] = updated
                ws.recent_seepage_reports.append(report)

                # Re-lock HITL approval if a critical seepage mutation invalidates prior gate plan
                if new_rho >= 0.55 and ws.optimization is not None:
                    ws.optimization = ws.optimization.model_copy(
                        update={
                            "hitl_status": "PENDING_HUMAN_APPROVAL",
                            "approved_by": None,
                            "approved_at_iso": None,
                        }
                    )

                self._record_trace(ws, trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="seepage_report_applied",
                    actor=report.source_model,
                    trace_id=trace_id,
                    payload={
                        "tank_id": report.tank_id,
                        "failure_mode": report.failure_mode,
                        "mutated_rho": new_rho,
                        "structural_urgency_0_4": report.structural_urgency_0_4,
                    },
                )
                return self._publish(ws)

    def apply_signed_telemetry(
        self,
        telemetry: SignedEdgeTelemetry,
        workspace_id: str = "thirappane-default",
    ) -> tuple[CascadeSnapshot, FailureModeEvent | None]:
        """Verify signed edge telemetry via FM-02 mass-conservation guard and update state."""
        with self.tracer.start_as_current_span("ellanga.store.apply_signed_telemetry") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.tank_id", telemetry.tank_id)
            with self._lock:
                ws = self._get_or_init_ws(workspace_id)
                spec = THIRAPPANE_TANKS[telemetry.tank_id]
                cur = ws.tanks_state[telemetry.tank_id]
                upstream_spill = sum(
                    ws.tanks_state[uid].outflow_spill_m3s
                    for uid in spec.upstream_ids
                    if uid in ws.tanks_state
                )
                check = self.reliability_guards.check_fm02_byzantine_sensor(
                    tank_id=telemetry.tank_id,
                    reported_level_m=telemetry.water_level_m,
                    state=cur,
                    spec=spec,
                    upstream_spill_m3s=upstream_spill,
                    rain_mm_hr=max(telemetry.rainfall_mm_hr, cur.rainfall_mm_hr),
                )
                if check.quarantined:
                    ws.tanks_state[telemetry.tank_id] = check.updated_state
                    if check.event is not None:
                        ws.failure_mode_events.append(check.event)
                        self._record_trace(ws, check.event.trace_id)
                    self.audit_repo.append_audit(
                        workspace_id=ws.workspace_id,
                        event_type="telemetry_quarantined_fm02",
                        actor=telemetry.device_id,
                        trace_id=check.event.trace_id if check.event else trace_id,
                        payload={
                            "tank_id": telemetry.tank_id,
                            "reported_level_m": telemetry.water_level_m,
                            "reported_delta_v_m3": check.reported_delta_v_m3,
                            "physical_max_inflow_m3": check.physical_max_inflow_m3,
                        },
                    )
                    return self._publish(ws), check.event

                new_storage = level_m_to_storage_m3(spec, telemetry.water_level_m)
                # Elevated toe moisture gently informs bund fragility without overriding critical piping
                moisture_rho = round(min(0.95, max(0.0, (telemetry.toe_moisture_pct - 55.0) / 50.0)), 4)
                eff_rho = max(cur.bund_fragility_rho, moisture_rho)
                source_label = "esp32_live" if telemetry.is_hardware else "virtual_emitter"
                updated = build_tank_state(
                    spec=spec,
                    timestamp_iso=ws.virtual_clock_iso,
                    storage_m3=new_storage,
                    inflow_m3s=cur.inflow_m3s,
                    outflow_sluice_m3s=cur.outflow_sluice_m3s,
                    outflow_spill_m3s=cur.outflow_spill_m3s,
                    return_flow_in_m3s=cur.return_flow_in_m3s,
                    rainfall_mm_hr=telemetry.rainfall_mm_hr,
                    sluice_notch=cur.sluice_notch,
                    bund_fragility_rho=eff_rho,
                    regime=ws.regime,
                    sar_last_pass_iso=cur.sar_last_pass_iso,
                    sar_uncertainty_pct=cur.sar_uncertainty_pct,
                    telemetry_source=source_label,
                    trust_score=0.98,
                    degraded_mode=False,
                )
                ws.tanks_state[telemetry.tank_id] = updated
                self._record_trace(ws, trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="telemetry_ingested",
                    actor=telemetry.device_id,
                    trace_id=trace_id,
                    payload={
                        "tank_id": telemetry.tank_id,
                        "water_level_m": telemetry.water_level_m,
                        "rainfall_mm_hr": telemetry.rainfall_mm_hr,
                        "source": source_label,
                    },
                )
                return self._publish(ws), None

    def run_negotiation_and_optimize(
        self,
        workspace_id: str = "thirappane-default",
        *,
        available_crews: int = 2,
        forecast_rain_24h_mm: float | None = None,
    ) -> CascadeSnapshot:
        """Execute bounded ADK/A2A Govi Samithiya negotiation + wired MCP CP-SAT optimization."""
        with self._lock:
            ws = self._get_or_init_ws(workspace_id)
            eff_rain = (
                float(forecast_rain_24h_mm)
                if forecast_rain_24h_mm is not None
                else _peak_24h_rain_mm(ws.scenario.rainfall_series_mm_hr, ws.hour_cursor)
            )
            outcome = self.negotiation_engine.run_negotiation(
                specs=ws.tanks_static,
                states=ws.tanks_state,
                forecast_rain_24h_mm=eff_rain,
                regime=ws.regime,
                optimizer=self.optimizer,
                available_crews=available_crews,
                scenario_key=ws.scenario.key,
            )
            ws.negotiation_rounds = list(outcome.rounds)
            ws.optimization = outcome.optimization
            for tid in outcome.trace_ids:
                self._record_trace(ws, tid)
            primary_trace = outcome.trace_ids[0] if outcome.trace_ids else "0" * 32
            self.audit_repo.append_audit(
                workspace_id=ws.workspace_id,
                event_type="negotiation_and_cpsat_completed",
                actor="cascade_arbitrator",
                trace_id=primary_trace,
                payload={
                    "rounds": len(outcome.rounds),
                    "solver_status": outcome.optimization.solver_status,
                    "solve_ms": outcome.optimization.solve_ms,
                    "hitl_status": outcome.optimization.hitl_status,
                    "llm_used": outcome.llm_used,
                    "models_invoked": outcome.models_invoked,
                    "mcp_tools_invoked": outcome.mcp_tools_invoked,
                },
            )
            return self._publish(ws)

    def approve_optimization(
        self,
        approved_by: str,
        workspace_id: str = "thirappane-default",
    ) -> CascadeSnapshot:
        """Enforce HITL authorization and apply CP-SAT verified sorowwa gate notches."""
        actor = approved_by.strip()
        if not actor:
            raise ValueError("approved_by must be a non-empty operator identifier")
        with self.tracer.start_as_current_span("ellanga.store.approve_optimization") as span:
            trace_id = format_span_trace_id(span)
            with self._lock:
                ws = self._get_or_init_ws(workspace_id)
                if ws.optimization is None:
                    raise ValueError(
                        "No pending optimization to approve; run negotiation & CP-SAT first."
                    )
                approved_at = _utc_now_iso()
                ws.optimization = ws.optimization.model_copy(
                    update={
                        "hitl_status": "APPROVED",
                        "approved_by": actor,
                        "approved_at_iso": approved_at,
                    }
                )
                for action in ws.optimization.actions:
                    cur = ws.tanks_state[action.tank_id]
                    ws.tanks_state[action.tank_id] = cur.model_copy(
                        update={"sluice_notch": action.recommended_notch}
                    )
                self._record_trace(ws, trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="hitl_optimization_approved",
                    actor=actor,
                    trace_id=trace_id,
                    payload={
                        "approved_at_iso": approved_at,
                        "notches": {a.tank_id: a.recommended_notch for a in ws.optimization.actions},
                    },
                )
                return self._publish(ws)

    def override_optimization(
        self,
        approved_by: str,
        notch_overrides: dict[TankId, int],
        *,
        reason: str = "",
        workspace_id: str = "thirappane-default",
    ) -> CascadeSnapshot:
        """Record human engineer override of CP-SAT gate schedule clamped to physical notches."""
        actor = approved_by.strip()
        if not actor:
            raise ValueError("approved_by must be a non-empty operator identifier")
        with self.tracer.start_as_current_span("ellanga.store.override_optimization") as span:
            trace_id = format_span_trace_id(span)
            with self._lock:
                ws = self._get_or_init_ws(workspace_id)
                if ws.optimization is None:
                    raise ValueError(
                        "No optimization plan exists to override; run negotiation & CP-SAT first."
                    )
                approved_at = _utc_now_iso()
                updated_actions = []
                applied_notches: dict[str, int] = {}
                for action in ws.optimization.actions:
                    spec = THIRAPPANE_TANKS[action.tank_id]
                    if action.tank_id in notch_overrides:
                        clamped = max(0, min(spec.sluice_notches, int(notch_overrides[action.tank_id])))
                        target_q = round((clamped / spec.sluice_notches) * spec.sluice_q_max_m3s, 4)
                        action = action.model_copy(
                            update={
                                "recommended_notch": clamped,
                                "target_release_m3s": target_q,
                                "explanation_en": (
                                    f"{action.explanation_en} [Human override by {actor}: notch "
                                    f"{clamped}/{spec.sluice_notches}. {reason}]"
                                ).strip(),
                            }
                        )
                    updated_actions.append(action)
                    applied_notches[action.tank_id] = action.recommended_notch
                    cur = ws.tanks_state[action.tank_id]
                    ws.tanks_state[action.tank_id] = cur.model_copy(
                        update={"sluice_notch": action.recommended_notch}
                    )

                ws.optimization = ws.optimization.model_copy(
                    update={
                        "actions": updated_actions,
                        "hitl_status": "OVERRIDDEN",
                        "approved_by": actor,
                        "approved_at_iso": approved_at,
                    }
                )
                self._record_trace(ws, trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="hitl_optimization_overridden",
                    actor=actor,
                    trace_id=trace_id,
                    payload={
                        "approved_at_iso": approved_at,
                        "reason": reason,
                        "notches": applied_notches,
                    },
                )
                return self._publish(ws)

    def set_offline_mode(
        self,
        offline: bool,
        workspace_id: str = "thirappane-default",
    ) -> CascadeSnapshot:
        """Toggle simulated offline / cellular-blackout village-gateway mode."""
        with self.tracer.start_as_current_span("ellanga.store.set_offline_mode") as span:
            trace_id = format_span_trace_id(span)
            with self._lock:
                ws = self._get_or_init_ws(workspace_id)
                ws.offline_mode_simulated = bool(offline)
                self._record_trace(ws, trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="offline_mode_toggled",
                    actor="operator",
                    trace_id=trace_id,
                    payload={"offline_mode_simulated": ws.offline_mode_simulated},
                )
                return self._publish(ws)

    def inspect_and_record_prompt(
        self,
        text: str,
        *,
        tank_id: TankId | None = None,
        source: str = "operator_chat",
        workspace_id: str = "thirappane-default",
    ) -> PromptGuardResult:
        """Run Model Armor / local firewall and record any blocked injection into workspace audit."""
        result = self.model_armor.sanitize_user_prompt(text, tank_id=tank_id, source=source)
        with self._lock:
            ws = self._get_or_init_ws(workspace_id)
            self._record_trace(ws, result.trace_id)
            if result.event is not None:
                ws.failure_mode_events.append(result.event)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="prompt_injection_blocked",
                    actor=source,
                    trace_id=result.trace_id,
                    payload={"reason": result.reason, "matched_rules": result.matched_rules},
                )
                self._publish(ws)
        return result

    def trigger_silent_blackout(
        self,
        tank_id: TankId,
        workspace_id: str = "thirappane-default",
    ) -> tuple[CascadeSnapshot, FailureModeEvent]:
        """Trigger FM-01 silent blackout failover on `tank_id` and broadcast updated snapshot."""
        with self._lock:
            ws = self._get_or_init_ws(workspace_id)
            event = self.reliability_guards.trigger_fm01_silent_blackout(
                tank_id=tank_id,
                states=ws.tanks_state,
                sar_obs=ws.sar_observations,
            )
            ws.failure_mode_events.append(event)
            self._record_trace(ws, event.trace_id)
            self.audit_repo.append_audit(
                workspace_id=ws.workspace_id,
                event_type="fm01_silent_blackout",
                actor="reliability_guard",
                trace_id=event.trace_id,
                payload={"tank_id": tank_id, "mitigation": event.mitigation_action},
            )
            return self._publish(ws), event

    def resolve_split_brain(
        self,
        *,
        tank_id: TankId,
        local_policy: SafetyPolicy,
        local_epoch: int,
        cloud_policy: SafetyPolicy,
        cloud_epoch: int,
        workspace_id: str = "thirappane-default",
    ) -> tuple[CascadeSnapshot, SplitBrainResolution]:
        """Execute FM-03 Safety-Dominant Lattice CRDT merge and audit the reconciliation."""
        with self._lock:
            ws = self._get_or_init_ws(workspace_id)
            res = self.reliability_guards.resolve_fm03_split_brain(
                local_policy=local_policy,
                local_epoch=local_epoch,
                cloud_policy=cloud_policy,
                cloud_epoch=cloud_epoch,
                tank_id=tank_id,
            )
            ws.failure_mode_events.append(res.event)
            self._record_trace(ws, res.event.trace_id)
            self.audit_repo.append_audit(
                workspace_id=ws.workspace_id,
                event_type="fm03_split_brain_merge",
                actor="reliability_guard",
                trace_id=res.event.trace_id,
                payload=res.model_dump(exclude={"event"}),
            )
            return self._publish(ws), res

    def escalate_unacked_alert(
        self,
        alert: AlertBriefing,
        primary_channel_acked: bool,
        workspace_id: str = "thirappane-default",
    ) -> tuple[CascadeSnapshot, AlertEscalationResult]:
        """Run FM-04 unacked-alert supervisor, store resulting alert, and broadcast."""
        with self._lock:
            ws = self._get_or_init_ws(workspace_id)
            res = self.reliability_guards.handle_fm04_unacked_alert(
                alert=alert,
                primary_channel_acked=primary_channel_acked,
            )
            # Replace existing alert with same alert_id if present, else append
            replaced = False
            for idx, existing in enumerate(ws.alerts):
                if existing.alert_id == res.alert.alert_id:
                    ws.alerts[idx] = res.alert
                    replaced = True
                    break
            if not replaced:
                ws.alerts.append(res.alert)
            if res.event is not None:
                ws.failure_mode_events.append(res.event)
                self._record_trace(ws, res.event.trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="fm04_unacked_alert_escalation",
                    actor="reliability_guard",
                    trace_id=res.event.trace_id,
                    payload={"alert_id": res.alert.alert_id, "retry_ladder": res.retry_ladder},
                )
            return self._publish(ws), res

    def record_failure_mode_event(
        self,
        event: FailureModeEvent,
        workspace_id: str = "thirappane-default",
    ) -> CascadeSnapshot:
        """Record an externally created `FailureModeEvent` into workspace history & audit log."""
        with self._lock:
            ws = self._get_or_init_ws(workspace_id)
            ws.failure_mode_events.append(event)
            self._record_trace(ws, event.trace_id)
            self.audit_repo.append_audit(
                workspace_id=ws.workspace_id,
                event_type=event.code,
                actor=event.detected_by,
                trace_id=event.trace_id,
                payload=event.model_dump(),
            )
            return self._publish(ws)

    def record_alert(
        self,
        alert: AlertBriefing,
        workspace_id: str = "thirappane-default",
    ) -> CascadeSnapshot:
        """Append an audited multilingual `AlertBriefing` and publish to SSE subscribers."""
        with self.tracer.start_as_current_span("ellanga.store.record_alert") as span:
            trace_id = format_span_trace_id(span)
            with self._lock:
                ws = self._get_or_init_ws(workspace_id)
                ws.alerts.append(alert)
                self._record_trace(ws, trace_id)
                self.audit_repo.append_audit(
                    workspace_id=ws.workspace_id,
                    event_type="alert_dispatched",
                    actor="alert_pipeline",
                    trace_id=trace_id,
                    payload={
                        "alert_id": alert.alert_id,
                        "tank_id": alert.tank_id,
                        "lang": alert.lang,
                        "severity": alert.severity,
                        "delivery_status": alert.delivery_status,
                        "lexical_audit_passed": alert.lexical_audit_passed,
                    },
                )
                return self._publish(ws)

    def list_audit_logs(
        self, workspace_id: str = "thirappane-default", limit: int = 50
    ) -> list[dict[str, Any]]:
        """Read recent persisted audit log entries from local SQLite WAL."""
        return self.audit_repo.list_audit_logs(workspace_id, limit=limit)

    def list_workspaces(self) -> list[str]:
        """Return currently initialized workspace IDs."""
        with self._lock:
            return sorted(self._workspaces.keys())


_GLOBAL_STORE: CascadeStore | None = None
_STORE_LOCK = threading.Lock()


def get_cascade_store() -> CascadeStore:
    """Return process-wide singleton `CascadeStore` for FastAPI routes."""
    global _GLOBAL_STORE
    with _STORE_LOCK:
        if _GLOBAL_STORE is None:
            _GLOBAL_STORE = CascadeStore()
        return _GLOBAL_STORE


def validate_scenario_key(scenario_key: str) -> ScenarioKey:
    """Validate scenario_key string into typed ScenarioKey."""
    valid = ("cyclone_ditwah_72h", "aluth_divulwewa_seepage", "yala_2026_drought")
    if scenario_key not in valid:
        raise ValueError(f"Unknown scenario '{scenario_key}'. Expected one of: {', '.join(valid)}")
    return cast(ScenarioKey, scenario_key)
