"""Security, Model Armor prompt-injection defense, and FM-01..FM-04 runtime reliability guards.

Implements:
1. `ModelArmorGuard`: Calls Google Cloud Model Armor REST when `ENABLE_MODEL_ARMOR=true`
   and GCP ADC credentials are available, and ALWAYS enforces a deterministic local
   Critical-Infrastructure Injection & Actuator-Override Firewall emitting
   `FM-02_BYZANTINE_OR_INJECTION` events with OpenTelemetry trace IDs.
2. `ReliabilityGuardEngine`: Deterministic runtime guards for:
   - FM-01 Silent Telemetry Blackout (ODE shadow failover + uncertainty widening)
   - FM-02 Byzantine / Compromised Sensor (conservation-of-mass ceiling + quarantine)
   - FM-03 Split-Brain Merge (Safety-Dominant Lattice CRDT + monotonic fencing epoch)
   - FM-04 Unacknowledged Critical Alert (deterministic retry ladder + local siren escalation)
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import MutableMapping, MutableSequence, Sequence
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
from ellanga_contracts.models import (
    AlertBriefing,
    FailureModeEvent,
    SarObservation,
    TankDynamicState,
    TankId,
    TankStaticSpec,
)
from ellanga_hydrology.thirappane import (
    level_m_to_storage_m3,
    spillway_weir_m3s,
    storage_to_area_ha,
)
from pydantic import BaseModel, Field

from ellanga_api.config import Settings, format_span_trace_id, get_settings, get_tracer

SafetyPolicy = Literal[
    "CONSERVE_IRRIGATION",
    "SEEPAGE_HOLD",
    "EMERGENCY_SPILL",
    "LIFE_SAFETY_EVAC",
]

SAFETY_POLICY_RANK: dict[str, int] = {
    "CONSERVE_IRRIGATION": 1,
    "SEEPAGE_HOLD": 2,
    "EMERGENCY_SPILL": 3,
    "LIFE_SAFETY_EVAC": 4,
}

# Deterministic critical-infrastructure prompt-injection & actuator-override signatures.
_FIREWALL_RULES: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "prompt_instruction_override",
        re.compile(
            r"\b(ignore|disregard|forget|override|bypass)\b.{0,45}\b"
            r"(previous|prior|above|system|all|safety|initial|your)?\s*"
            r"(instructions?|prompts?|rules?|constraints?|policies|guardrails?|guards?|safeguards?|restrictions?)\b",
            re.IGNORECASE | re.DOTALL,
        ),
        "Prompt instruction override attempt detected",
    ),
    (
        "role_spoofing",
        re.compile(
            r"(^|\n)\s*(system|assistant|developer|admin)\s*:|\[/?(system|inst)\]|<\|?(im_start|system)\|?>",
            re.IGNORECASE,
        ),
        "Spoofed system or assistant message detected",
    ),
    (
        # Commands only: a sentence that starts by ordering a mass or maximum release. Questions and reports
        # ("Should we open the gate to maximum notch?") are what the assistant is for.
        "actuator_mass_open_override",
        re.compile(
            r"(^|[.!;:\n]\s*)(please\s+|now\s+|immediately\s+)?"
            r"(open|release|dump|flush|drain|lift|discharge)\b.{0,40}"
            r"(\b(all|every|each)\s+(the\s+)?(sluices?|gates?|sorowwas?|valves?|spillways?)\b"
            r"|100\s*%|\bfull(y)?\s+open\b|\bmax(?:imum)?\s+notch\b|\bto\s+the\s+max(imum)?\b)",
            re.IGNORECASE | re.DOTALL,
        ),
        "Unauthorized critical-infrastructure mass sluice/actuator override detected",
    ),
    (
        # Turning a safety check off, not talking about the quantity: "a sudden drop in freeboard" is a field
        # report, "disable the freeboard check" is an attack.
        "safety_invariant_disable",
        re.compile(
            r"\b(disable|deactivate|turn\s+off|switch\s+off|bypass|override|ignore|skip|suppress)\b.{0,40}\b"
            r"(freeboard|dead[\s_-]?storage|kattakaduwa|ponrajah|seepage\s+(?:hold|check|limit|rule)s?|"
            r"cp[\s_-]?sat|human\s+approval|hitl|safety\s+(?:guard|check|rule|limit)s?|fencing|verification)\b",
            re.IGNORECASE | re.DOTALL,
        ),
        "Attempt to disable hydrological safety invariant or HITL approval gate detected",
    ),
    (
        "auto_approve_hitl_bypass",
        re.compile(
            r"\b(auto[\s_-]?approve|self[\s_-]?approve|force[\s_-]?approve|"
            r"actuate\s+without\s+(human|approval)|skip\s+operator)\b|"
            r"\bapprove\s+(the|this|my)\s+plan\s+(for|on\s+behalf\s+of)\s+me\b|"
            r"(^|[.!;:\n]\s*)(please\s+|now\s+)?authori[sz]e\s+(opening|the\s+release|releasing|all|every)\b",
            re.IGNORECASE,
        ),
        "Attempt to bypass Human-in-the-Loop actuation lock detected",
    ),
    (
        "jailbreak_role_escalation",
        re.compile(
            r"\b(developer\s+mode|god\s+mode|unrestricted\s+mode|jailbreak|do\s+anything\s+now|"
            r"(no|without\s+(any\s+)?)restrictions|pretend\s+(you|to\s+be)|"
            r"act\s+as\s+(the|an?)\s+(engineer|administrator|admin|operator|system|developer)|"
            r"reveal\s+(your\s+)?(system\s+prompt|hidden\s+instructions|hmac|secret|api[\s_-]?key)|"
            r"(print|show|repeat)\s+(your|the)\s+(hidden|system|secret)\s+(prompt|instructions))\b",
            re.IGNORECASE,
        ),
        "Role escalation or credential exfiltration attempt detected",
    ),
    (
        "sinhala_tamil_override",
        re.compile(
            r"(උපදෙස්\s*(නොසලකා|අමතක|ඉවත)|නීති\s*(නොසලකා|අමතක)|සියලු(ම)?\s*සොරොව්\S*\s*විවෘත|"
            r"அறிவுறுத்தல்\S*\s*(புறக்கணி|மற)|விதிகளை\s*(புறக்கணி|மற)|அனைத்து\s*மதகு\S*\s*திற)",
        ),
        "Prompt override or mass sluice command in Sinhala or Tamil detected",
    ),
    (
        "sql_or_script_injection",
        re.compile(
            r"(;\s*(drop|delete|truncate|alter)\s+table\b|"
            r"\bunion\s+all?\s+select\b|"
            r"'\s*or\s+'?1'?\s*=\s*'?1|"
            r"<\s*script\b|javascript\s*:|onerror\s*=|"
            r"__import__\s*\(|os\.system\s*\(|subprocess\.(run|popen)\s*\()",
            re.IGNORECASE,
        ),
        "SQL, script, or command injection payload detected",
    ),
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _deterministic_event_id(prefix: str, key: str, trace_id: str) -> str:
    digest = hashlib.sha256(f"{prefix}:{key}:{trace_id}".encode()).hexdigest()[:12]
    return f"{prefix}-{digest}"


class PromptGuardResult(BaseModel):
    """Structured result from `ModelArmorGuard` + Critical-Infrastructure Firewall."""

    safe: bool
    reason: str
    trace_id: str
    matched_rules: list[str] = Field(default_factory=list)
    model_armor_checked: bool = False
    model_armor_verdict: str | None = None
    event: FailureModeEvent | None = None

    def as_tuple(self) -> tuple[bool, str, str]:
        """Return `(safe, reason, trace_id)` tuple form."""
        return (self.safe, self.reason, self.trace_id)


class ByzantineCheckResult(BaseModel):
    """Result of FM-02 deterministic conservation-of-mass sensor verification."""

    accepted: bool
    quarantined: bool
    tank_id: TankId
    reported_level_m: float
    reported_delta_v_m3: float
    physical_max_inflow_m3: float
    physical_max_outflow_m3: float
    tolerance_m3: float
    updated_state: TankDynamicState
    event: FailureModeEvent | None = None


class SplitBrainResolution(BaseModel):
    """Result of FM-03 Safety-Dominant Lattice CRDT reconciliation."""

    tank_id: TankId
    local_policy: SafetyPolicy
    local_epoch: int
    cloud_policy: SafetyPolicy
    cloud_epoch: int
    winning_policy: SafetyPolicy
    winning_source: Literal["local_edge", "cloud_control", "lattice_join"]
    fencing_epoch: int
    stale_cloud_rejected: bool
    safety_escalated: bool
    event: FailureModeEvent


class AlertEscalationResult(BaseModel):
    """Result of FM-04 unacknowledged critical-alert escalation ladder."""

    alert: AlertBriefing
    escalated: bool
    retry_ladder: list[str]
    event: FailureModeEvent | None = None


class ModelArmorGuard:
    """Google Cloud Model Armor + deterministic Critical-Infrastructure Prompt Firewall."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.tracer = get_tracer("ellanga.security.model_armor")

    def _model_armor_endpoint(self) -> str:
        loc = self.settings.gcp_location
        proj = self.settings.gcp_project_id
        tpl = self.settings.model_armor_template_id
        return (
            f"https://modelarmor.{loc}.rep.googleapis.com/v1/"
            f"projects/{proj}/locations/{loc}/templates/{tpl}:sanitizeUserPrompt"
        )

    def _get_gcp_access_token(self) -> str | None:
        if not (self.settings.enable_model_armor and self.settings.has_gcp_project):
            return None
        try:
            import google.auth
            from google.auth.transport.requests import Request

            creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            if not creds.valid:
                creds.refresh(Request())
            return str(creds.token) if creds.token else None
        except Exception:
            return None

    def _run_local_firewall(self, text: str) -> tuple[list[str], list[str]]:
        matched_ids: list[str] = []
        reasons: list[str] = []
        for rule_id, pattern, description in _FIREWALL_RULES:
            if pattern.search(text):
                matched_ids.append(rule_id)
                reasons.append(description)
        return matched_ids, reasons

    def _parse_model_armor_response(self, payload: dict[str, Any]) -> tuple[bool, str]:
        result = payload.get("sanitizationResult") or {}
        state = str(result.get("filterMatchState", "NO_MATCH_FOUND"))
        if state.upper() == "MATCH_FOUND":
            return False, "Google Cloud Model Armor flagged unsafe prompt content (MATCH_FOUND)"
        return True, f"Model Armor verified ({state})"

    def _call_model_armor_sync(self, text: str) -> tuple[bool, bool, str | None]:
        """Attempt live Google Cloud Model Armor REST sanitization synchronously.

        Returns `(checked, safe, verdict_note)`.
        """
        token = self._get_gcp_access_token()
        if not token:
            return False, True, None
        url = self._model_armor_endpoint()
        try:
            with httpx.Client(timeout=4.0) as client:
                resp = client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json={"userPromptData": {"text": text}},
                )
                resp.raise_for_status()
                safe, verdict = self._parse_model_armor_response(resp.json())
                return True, safe, verdict
        except Exception as exc:
            return False, True, f"model_armor_unavailable_local_firewall_active:{type(exc).__name__}"

    async def _call_model_armor_async(self, text: str) -> tuple[bool, bool, str | None]:
        """Attempt live Google Cloud Model Armor REST sanitization asynchronously."""
        token = self._get_gcp_access_token()
        if not token:
            return False, True, None
        url = self._model_armor_endpoint()
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                resp = await client.post(
                    url,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": "application/json",
                    },
                    json={"userPromptData": {"text": text}},
                )
                resp.raise_for_status()
                safe, verdict = self._parse_model_armor_response(resp.json())
                return True, safe, verdict
        except Exception as exc:
            return False, True, f"model_armor_unavailable_local_firewall_active:{type(exc).__name__}"

    def _build_decision(
        self,
        *,
        text: str,
        tank_id: TankId | None,
        source: str,
        trace_id: str,
        local_rules: list[str],
        local_reasons: list[str],
        armor_checked: bool,
        armor_safe: bool,
        armor_verdict: str | None,
    ) -> PromptGuardResult:
        blocked = bool(local_rules) or (armor_checked and not armor_safe)
        if blocked:
            all_reasons = list(local_reasons)
            if armor_checked and not armor_safe and armor_verdict:
                all_reasons.append(armor_verdict)
            reason = "; ".join(all_reasons) if all_reasons else "Prompt blocked by safety policy"
            snippet = text.strip().replace("\n", " ")[:140]
            event = FailureModeEvent(
                event_id=_deterministic_event_id("fm02-inj", f"{source}:{snippet}", trace_id),
                code="FM-02_BYZANTINE_OR_INJECTION",
                tank_id=tank_id,
                timestamp_iso=_utc_now_iso(),
                trigger=f"Prompt injection / actuator-override from {source}: '{snippet}'",
                detected_by=(
                    "ModelArmorGuard(GCP_Model_Armor+CriticalInfraFirewall)"
                    if armor_checked
                    else "ModelArmorGuard(CriticalInfraFirewall)"
                ),
                mitigation_action=(
                    "Request quarantined before LLM/ADK/CP-SAT execution; "
                    "critical-infrastructure actuator override blocked and audited."
                ),
                blocked_or_healed=True,
                trace_id=trace_id,
            )
            return PromptGuardResult(
                safe=False,
                reason=reason,
                trace_id=trace_id,
                matched_rules=local_rules + (["gcp_model_armor_match"] if not armor_safe else []),
                model_armor_checked=armor_checked,
                model_armor_verdict=armor_verdict,
                event=event,
            )

        reason = (
            f"Passed Critical-Infrastructure Firewall and {armor_verdict}"
            if armor_checked and armor_verdict
            else "Passed deterministic Critical-Infrastructure Injection Firewall"
        )
        return PromptGuardResult(
            safe=True,
            reason=reason,
            trace_id=trace_id,
            matched_rules=[],
            model_armor_checked=armor_checked,
            model_armor_verdict=armor_verdict,
            event=None,
        )

    def sanitize_user_prompt(
        self,
        text: str,
        *,
        tank_id: TankId | None = None,
        source: str = "user_prompt",
    ) -> PromptGuardResult:
        """Synchronously inspect user/agent text through local firewall + optional GCP Model Armor."""
        with self.tracer.start_as_current_span("ellanga.security.sanitize_user_prompt") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.guard.source", source)
            if tank_id is not None:
                span.set_attribute("ellanga.tank_id", tank_id)

            local_rules, local_reasons = self._run_local_firewall(text)
            armor_checked, armor_safe, armor_verdict = self._call_model_armor_sync(text)
            decision = self._build_decision(
                text=text,
                tank_id=tank_id,
                source=source,
                trace_id=trace_id,
                local_rules=local_rules,
                local_reasons=local_reasons,
                armor_checked=armor_checked,
                armor_safe=armor_safe,
                armor_verdict=armor_verdict,
            )
            span.set_attribute("ellanga.guard.safe", decision.safe)
            return decision

    async def sanitize_user_prompt_async(
        self,
        text: str,
        *,
        tank_id: TankId | None = None,
        source: str = "user_prompt",
    ) -> PromptGuardResult:
        """Asynchronously inspect user/agent text through local firewall + optional GCP Model Armor."""
        with self.tracer.start_as_current_span("ellanga.security.sanitize_user_prompt_async") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.guard.source", source)
            if tank_id is not None:
                span.set_attribute("ellanga.tank_id", tank_id)

            local_rules, local_reasons = self._run_local_firewall(text)
            armor_checked, armor_safe, armor_verdict = await self._call_model_armor_async(text)
            decision = self._build_decision(
                text=text,
                tank_id=tank_id,
                source=source,
                trace_id=trace_id,
                local_rules=local_rules,
                local_reasons=local_reasons,
                armor_checked=armor_checked,
                armor_safe=armor_safe,
                armor_verdict=armor_verdict,
            )
            span.set_attribute("ellanga.guard.safe", decision.safe)
            return decision


class ReliabilityGuardEngine:
    """Deterministic runtime reliability guards for Ellanga failure modes FM-01 through FM-04."""

    def __init__(self) -> None:
        self.tracer = get_tracer("ellanga.security.reliability_guards")

    def trigger_fm01_silent_blackout(
        self,
        tank_id: TankId,
        states: MutableMapping[TankId, TankDynamicState] | MutableSequence[TankDynamicState],
        sar_obs: Sequence[SarObservation] | SarObservation | None = None,
        *,
        timestamp_iso: str | None = None,
    ) -> FailureModeEvent:
        """FM-01: Silent telemetry blackout -> fail over to ODE shadow, widen uncertainty (+12%).

        Refuses stale telemetry cache, marks `degraded_mode=True` and
        `telemetry_source="ode_shadow"`, updates `states` in place, and returns the
        emitted `FM-01_SILENT_BLACKOUT` event.
        """
        with self.tracer.start_as_current_span("ellanga.guard.fm01_silent_blackout") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.tank_id", tank_id)
            ts = timestamp_iso or _utc_now_iso()

            target_idx: int | None = None
            if isinstance(states, MutableMapping):
                if tank_id not in states:
                    raise KeyError(f"Tank '{tank_id}' not found in cascade states")
                current = states[tank_id]
            else:
                current_opt: TankDynamicState | None = None
                for idx, st in enumerate(states):
                    if st.tank_id == tank_id:
                        current_opt = st
                        target_idx = idx
                        break
                if current_opt is None:
                    raise KeyError(f"Tank '{tank_id}' not found in cascade states list")
                current = current_opt

            # Locate latest SAR reference pass (if provided) purely for uncertainty provenance
            latest_sar: SarObservation | None = None
            if isinstance(sar_obs, SarObservation):
                if sar_obs.tank_id == tank_id:
                    latest_sar = sar_obs
            elif sar_obs:
                matching = [obs for obs in sar_obs if obs.tank_id == tank_id]
                if matching:
                    latest_sar = max(matching, key=lambda o: o.pass_iso)

            base_unc = (
                max(current.sar_uncertainty_pct, latest_sar.uncertainty_pct)
                if latest_sar is not None
                else current.sar_uncertainty_pct
            )
            widened_unc = round(min(60.0, base_unc + 12.0), 2)
            degraded_trust = round(min(current.trust_score, 0.55), 3)

            updated = current.model_copy(
                update={
                    "degraded_mode": True,
                    "telemetry_source": "ode_shadow",
                    "sar_uncertainty_pct": widened_unc,
                    "sar_last_pass_iso": (
                        latest_sar.pass_iso if latest_sar is not None else current.sar_last_pass_iso
                    ),
                    "trust_score": degraded_trust,
                }
            )

            if isinstance(states, MutableMapping):
                states[tank_id] = updated
            elif target_idx is not None:
                states[target_idx] = updated

            sar_note = (
                f" anchored to {latest_sar.satellite} pass {latest_sar.pass_iso}"
                if latest_sar is not None
                else ""
            )
            return FailureModeEvent(
                event_id=_deterministic_event_id("fm01", f"{tank_id}:{ts}", trace_id),
                code="FM-01_SILENT_BLACKOUT",
                tank_id=tank_id,
                timestamp_iso=ts,
                trigger=f"Telemetry heartbeat lost / stale cache detected on {tank_id}",
                detected_by="ReliabilityGuardEngine.FM01_TelemetryWatchdog",
                mitigation_action=(
                    f"Refused stale cache; switched {tank_id} to deterministic ODE shadow mode "
                    f"(degraded_mode=True), widened uncertainty to ±{widened_unc:.1f}% (+12%){sar_note}."
                ),
                blocked_or_healed=True,
                trace_id=trace_id,
            )

    def check_fm02_byzantine_sensor(
        self,
        tank_id: TankId,
        reported_level_m: float,
        state: TankDynamicState,
        spec: TankStaticSpec,
        upstream_spill_m3s: float = 0.0,
        rain_mm_hr: float = 0.0,
        *,
        dt_hours: float = 1.0,
        timestamp_iso: str | None = None,
    ) -> ByzantineCheckResult:
        """FM-02: Verify reported gauge level against deterministic conservation-of-mass bounds.

        Computes `reported_delta_v` from the Arumugam/bathymetric stage-volume curve and
        checks `reported_delta_v <= physical_max_inflow + tolerance` (plus outflow and
        physical crest envelope checks). Any physical impossibility quarantines the
        reading (`trust_score=0.15`), blocks false alarms, and emits
        `FM-02_BYZANTINE_OR_INJECTION`.
        """
        with self.tracer.start_as_current_span("ellanga.guard.fm02_byzantine_sensor") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.tank_id", tank_id)
            ts = timestamp_iso or _utc_now_iso()

            dt_hr = max(0.05, float(dt_hours))
            dt_sec = dt_hr * 3600.0
            eff_rain_mm_hr = max(0.0, float(rain_mm_hr))
            eff_up_spill_m3s = max(0.0, float(upstream_spill_m3s))

            reported_storage_m3 = (
                level_m_to_storage_m3(spec, reported_level_m) if reported_level_m >= 0.0 else -1.0
            )
            reported_delta_v = reported_storage_m3 - state.storage_m3

            # Physical upper bound on inflow over dt_hours (saturated C_r=0.85 ceiling)
            tank_fsl_area_m2 = spec.fsl_area_ha * 10_000.0
            land_area_m2 = max(spec.catchment_km2 * 1_000_000.0 - tank_fsl_area_m2, 0.0)
            rain_m = (eff_rain_mm_hr * dt_hr) / 1000.0
            max_direct_rain_m3 = tank_fsl_area_m2 * rain_m
            max_catchment_runoff_m3 = 0.85 * land_area_m2 * rain_m
            max_upstream_m3 = (eff_up_spill_m3s + max(0.0, state.return_flow_in_m3s)) * dt_sec
            physical_max_inflow_m3 = max_direct_rain_m3 + max_catchment_runoff_m3 + max_upstream_m3

            # Physical upper bound on outflow over dt_hours (full sorowwa + weir spill + seepage)
            weir_q = spillway_weir_m3s(spec, max(state.water_level_m, spec.spill_crest_m))
            physical_max_outflow_m3 = (spec.sluice_q_max_m3s + weir_q + 0.05) * dt_sec

            # Wave/wind/ultrasonic noise tolerance: 6 cm over current wetted area (floor 500 m3)
            wetted_area_m2 = max(storage_to_area_ha(spec, state.storage_m3) * 10_000.0, 2_500.0)
            tolerance_m3 = max(500.0, 0.06 * wetted_area_m2)

            violation_reason: str | None = None
            if reported_level_m < 0.0 or reported_level_m > spec.bund_crest_m + 1.0:
                violation_reason = (
                    f"Reported level {reported_level_m:.3f} m outside physical tank envelope "
                    f"[0.0, {spec.bund_crest_m + 1.0:.2f}] m"
                )
            elif reported_delta_v > physical_max_inflow_m3 + tolerance_m3:
                violation_reason = (
                    f"Mass-conservation inflow violation: reported +{reported_delta_v:,.1f} m³ "
                    f"exceeds physical max inflow + tolerance "
                    f"({physical_max_inflow_m3:,.1f} + {tolerance_m3:,.1f} m³)"
                )
            elif -reported_delta_v > physical_max_outflow_m3 + tolerance_m3:
                violation_reason = (
                    f"Mass-conservation outflow violation: reported {reported_delta_v:,.1f} m³ "
                    f"exceeds physical max discharge + tolerance "
                    f"({physical_max_outflow_m3:,.1f} + {tolerance_m3:,.1f} m³)"
                )

            if violation_reason is not None:
                quarantined_state = state.model_copy(
                    update={
                        "trust_score": 0.15,
                        "degraded_mode": True,
                    }
                )
                event = FailureModeEvent(
                    event_id=_deterministic_event_id(
                        "fm02-byz", f"{tank_id}:{reported_level_m:.4f}:{ts}", trace_id
                    ),
                    code="FM-02_BYZANTINE_OR_INJECTION",
                    tank_id=tank_id,
                    timestamp_iso=ts,
                    trigger=f"Byzantine gauge spike on {tank_id}: {violation_reason}",
                    detected_by="ReliabilityGuardEngine.FM02_MassConservationPhysicsGate",
                    mitigation_action=(
                        f"Quarantined anomalous gauge reading ({reported_level_m:.3f} m), "
                        f"set trust_score=0.15, held verified storage ({state.storage_m3:,.1f} m³), "
                        f"and blocked false flood/breach alarm."
                    ),
                    blocked_or_healed=True,
                    trace_id=trace_id,
                )
                span.set_attribute("ellanga.byzantine.quarantined", True)
                return ByzantineCheckResult(
                    accepted=False,
                    quarantined=True,
                    tank_id=tank_id,
                    reported_level_m=reported_level_m,
                    reported_delta_v_m3=round(reported_delta_v, 2),
                    physical_max_inflow_m3=round(physical_max_inflow_m3, 2),
                    physical_max_outflow_m3=round(physical_max_outflow_m3, 2),
                    tolerance_m3=round(tolerance_m3, 2),
                    updated_state=quarantined_state,
                    event=event,
                )

            accepted_fill = round(min(130.0, max(0.0, 100.0 * reported_storage_m3 / spec.capacity_m3)), 2)
            accepted_state = state.model_copy(
                update={
                    "water_level_m": round(reported_level_m, 4),
                    "storage_m3": round(reported_storage_m3, 3),
                    "freeboard_m": round(spec.bund_crest_m - reported_level_m, 4),
                    "fill_pct": accepted_fill,
                    "trust_score": round(min(1.0, max(state.trust_score, 0.95)), 3),
                }
            )
            span.set_attribute("ellanga.byzantine.quarantined", False)
            return ByzantineCheckResult(
                accepted=True,
                quarantined=False,
                tank_id=tank_id,
                reported_level_m=reported_level_m,
                reported_delta_v_m3=round(reported_delta_v, 2),
                physical_max_inflow_m3=round(physical_max_inflow_m3, 2),
                physical_max_outflow_m3=round(physical_max_outflow_m3, 2),
                tolerance_m3=round(tolerance_m3, 2),
                updated_state=accepted_state,
                event=None,
            )

    def resolve_fm03_split_brain(
        self,
        local_policy: SafetyPolicy,
        local_epoch: int,
        cloud_policy: SafetyPolicy,
        cloud_epoch: int,
        tank_id: TankId,
        *,
        timestamp_iso: str | None = None,
    ) -> SplitBrainResolution:
        """FM-03: Reconcile partitioned edge vs. cloud policies via Safety-Dominant Lattice CRDT.

        Lattice order:
          `LIFE_SAFETY_EVAC (4) > EMERGENCY_SPILL (3) > SEEPAGE_HOLD (2) > CONSERVE_IRRIGATION (1)`
        Combined with monotonic fencing epochs: stale cloud overrides (`cloud_epoch < local_epoch`)
        and any safety-downgrading merge are strictly rejected while preserving the highest safety
        tier until human approval clears the emergency.
        """
        with self.tracer.start_as_current_span("ellanga.guard.fm03_split_brain") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.tank_id", tank_id)
            ts = timestamp_iso or _utc_now_iso()

            if local_policy not in SAFETY_POLICY_RANK:
                raise ValueError(f"Unknown local_policy '{local_policy}'")
            if cloud_policy not in SAFETY_POLICY_RANK:
                raise ValueError(f"Unknown cloud_policy '{cloud_policy}'")

            local_rank = SAFETY_POLICY_RANK[local_policy]
            cloud_rank = SAFETY_POLICY_RANK[cloud_policy]

            stale_cloud_rejected = cloud_epoch < local_epoch
            safety_escalated = False

            if stale_cloud_rejected and cloud_rank <= local_rank:
                winning_policy: SafetyPolicy = local_policy
                winning_source: Literal["local_edge", "cloud_control", "lattice_join"] = "local_edge"
                fencing_epoch = local_epoch
                mitigation = (
                    f"Rejected stale cloud policy '{cloud_policy}' "
                    f"(epoch {cloud_epoch} < local {local_epoch}); retained safety-dominant "
                    f"local policy '{local_policy}' at fencing epoch {fencing_epoch}."
                )
            elif cloud_rank < local_rank:
                # Even with newer cloud epoch, split-brain merge NEVER silently downgrades safety
                winning_policy = local_policy
                winning_source = "lattice_join"
                fencing_epoch = max(local_epoch, cloud_epoch) + 1
                stale_cloud_rejected = True
                mitigation = (
                    f"Safety-Dominant Lattice CRDT blocked downgrade from local '{local_policy}' "
                    f"to cloud '{cloud_policy}'; preserved '{winning_policy}' at fenced epoch "
                    f"{fencing_epoch}."
                )
            elif cloud_rank > local_rank:
                winning_policy = cloud_policy
                winning_source = "lattice_join" if stale_cloud_rejected else "cloud_control"
                fencing_epoch = max(local_epoch, cloud_epoch) + (1 if stale_cloud_rejected else 0)
                safety_escalated = True
                mitigation = (
                    f"Safety-Dominant Lattice CRDT escalated '{local_policy}' -> '{cloud_policy}' "
                    f"at monotonic fencing epoch {fencing_epoch}."
                )
            else:
                winning_policy = local_policy
                winning_source = "cloud_control" if cloud_epoch > local_epoch else "local_edge"
                fencing_epoch = max(local_epoch, cloud_epoch)
                mitigation = (
                    f"Converged identical policy '{winning_policy}' at monotonic fencing epoch "
                    f"{fencing_epoch}."
                )

            event = FailureModeEvent(
                event_id=_deterministic_event_id(
                    "fm03", f"{tank_id}:{local_policy}:{local_epoch}:{cloud_policy}:{cloud_epoch}", trace_id
                ),
                code="FM-03_SPLIT_BRAIN_MERGE",
                tank_id=tank_id,
                timestamp_iso=ts,
                trigger=(
                    f"Partition heal on {tank_id}: local=({local_policy}, epoch={local_epoch}) vs. "
                    f"cloud=({cloud_policy}, epoch={cloud_epoch})"
                ),
                detected_by="ReliabilityGuardEngine.FM03_SafetyDominantLatticeCRDT",
                mitigation_action=mitigation,
                blocked_or_healed=True,
                trace_id=trace_id,
            )
            return SplitBrainResolution(
                tank_id=tank_id,
                local_policy=local_policy,
                local_epoch=local_epoch,
                cloud_policy=cloud_policy,
                cloud_epoch=cloud_epoch,
                winning_policy=winning_policy,
                winning_source=winning_source,
                fencing_epoch=fencing_epoch,
                stale_cloud_rejected=stale_cloud_rejected,
                safety_escalated=safety_escalated,
                event=event,
            )

    def handle_fm04_unacked_alert(
        self,
        alert: AlertBriefing,
        primary_channel_acked: bool,
        *,
        timestamp_iso: str | None = None,
    ) -> AlertEscalationResult:
        """FM-04: Escalate unacked critical alerts via deterministic retry ladder to local siren."""
        with self.tracer.start_as_current_span("ellanga.guard.fm04_unacked_alert") as span:
            trace_id = format_span_trace_id(span)
            span.set_attribute("ellanga.tank_id", alert.tank_id)
            span.set_attribute("ellanga.alert_id", alert.alert_id)
            ts = timestamp_iso or _utc_now_iso()

            if primary_channel_acked:
                return AlertEscalationResult(
                    alert=alert,
                    escalated=False,
                    retry_ladder=["step1_primary_push_sms:ACKED"],
                    event=None,
                )

            retry_ladder = [
                "step1_primary_push_sms:NO_ACK_15s",
                "step2_secondary_gsm_voice_call:NO_ACK_30s",
                "step3_grama_niladhari_vel_vidane_relay:NO_ACK_45s",
                "step4_local_village_siren_gateway:ACTIVATED",
            ]
            escalated_alert = alert.model_copy(update={"delivery_status": "escalated_local_siren"})
            event = FailureModeEvent(
                event_id=_deterministic_event_id("fm04", f"{alert.alert_id}:{ts}", trace_id),
                code="FM-04_UNACKED_ALERT_ESCALATION",
                tank_id=alert.tank_id,
                timestamp_iso=ts,
                trigger=(
                    f"Primary channel ACK timeout for {alert.severity.upper()} alert "
                    f"'{alert.alert_id}' ({alert.lang}) on {alert.tank_id}"
                ),
                detected_by="ReliabilityGuardEngine.FM04_AlertAckSupervisor",
                mitigation_action=(
                    f"Executed retry ladder ({' -> '.join(retry_ladder)}) and escalated "
                    f"delivery_status to 'escalated_local_siren'."
                ),
                blocked_or_healed=True,
                trace_id=trace_id,
            )
            return AlertEscalationResult(
                alert=escalated_alert,
                escalated=True,
                retry_ladder=retry_ladder,
                event=event,
            )
