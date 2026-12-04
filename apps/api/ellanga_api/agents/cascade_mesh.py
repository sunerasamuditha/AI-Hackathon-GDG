"""Google ADK 2.15 + A2A v1.0 Thirappane 6-Tank Govi Samithiya Mesh & Cascade Arbitrator.

Builds:
1. Genuine `google.adk.agents.Agent` definitions for all 6 Thirappane *Govi Samithiya*
   tank agents plus the `cascade_arbitrator` supervisor agent, each wired strictly to
   Ellanga's registered `ellanga-hydrology-mcp` tools.
2. Genuine A2A v1.0 `a2a.types.AgentCard` protobuf objects serialized cleanly via
   `get_agent_card(agent_id) -> dict`.
3. `CascadeNegotiationEngine`: bounded 2-3 round Upstream vs. Downstream *Govi Samithiya*
   negotiation that optionally calls live `gemini-4-hydrogen` (tank bids) and
   `gemini-4-neon` (arbitrator, with auto-fallback to `gemini-4-hydrogen` on 403/404)
   via `google.genai.Client.interactions.create(...)`, or runs deterministic physics-grounded
   utility negotiation when offline/no-key. Converged bids are always verified by Google
   OR-Tools CP-SAT through the wired MCP tool `optimize_cascade_cpsat` and locked at
   `hitl_status="PENDING_HUMAN_APPROVAL"`.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal, cast

import a2a.types as a2a_types
from ellanga_contracts.models import (
    CascadeOptimizationResult,
    NegotiationRound,
    RegimeMode,
    TankBidProposal,
    TankDynamicState,
    TankId,
    TankStaticSpec,
)
from ellanga_hydrology import THIRAPPANE_TANKS, TOPOLOGICAL_ORDER, get_tank_specs_ordered
from ellanga_optimizer import CascadeOptimizer
from google.adk.agents import Agent
from google.protobuf import json_format
from pydantic import BaseModel, Field

from ellanga_api.config import Settings, format_span_trace_id, get_settings, get_tracer
from ellanga_api.mcp_server import invoke_mcp_tool

ARBITRATOR_AGENT_ID = "cascade_arbitrator"

CropStage = Literal["land_prep", "vegetative", "flowering", "harvest", "fallow_yala"]

# Alias normalization so routes & clients can query by tank_id or agent slug
_AGENT_ALIASES: dict[str, str] = {
    "arbitrator": ARBITRATOR_AGENT_ID,
    "cascade-arbitrator": ARBITRATOR_AGENT_ID,
    "cascade_arbitrator": ARBITRATOR_AGENT_ID,
    "ellanga-arbitrator": ARBITRATOR_AGENT_ID,
}
for _tid in TOPOLOGICAL_ORDER:
    _AGENT_ALIASES[_tid] = _tid
    _AGENT_ALIASES[f"{_tid}_agent"] = _tid
    _AGENT_ALIASES[f"{_tid}-agent"] = _tid
    _AGENT_ALIASES[f"{_tid}_govi_samithiya"] = _tid


def _mcp_get_specs() -> dict[str, Any]:
    """ADK tool wrapper calling wired MCP `get_thirappane_specs`."""
    return invoke_mcp_tool("get_thirappane_specs")


def _mcp_sluice_proof(tank_id: str, storm_rain_mm_24h: float = 300.0) -> dict[str, Any]:
    """ADK tool wrapper calling wired MCP `compute_small_sluice_physics_proof`."""
    return invoke_mcp_tool(
        "compute_small_sluice_physics_proof",
        tank_id=tank_id,
        storm_rain_mm_24h=storm_rain_mm_24h,
    )


def _mcp_water_balance(scenario_key: str = "cyclone_ditwah_72h", hours: int = 24) -> dict[str, Any]:
    """ADK tool wrapper calling wired MCP `run_cascade_water_balance`."""
    return invoke_mcp_tool("run_cascade_water_balance", scenario_key=scenario_key, hours=hours)


def _mcp_optimize_cpsat(
    scenario_key: str = "cyclone_ditwah_72h",
    regime: str | None = None,
    available_crews: int = 2,
) -> dict[str, Any]:
    """ADK tool wrapper calling wired MCP `optimize_cascade_cpsat`."""
    return invoke_mcp_tool(
        "optimize_cascade_cpsat",
        scenario_key=scenario_key,
        regime=regime,
        available_crews=available_crews,
    )


def _mcp_counterfactual(
    tank_id: str,
    force_notch: int,
    scenario_key: str = "cyclone_ditwah_72h",
) -> dict[str, Any]:
    """ADK tool wrapper calling wired MCP `prove_sluice_counterfactual`."""
    return invoke_mcp_tool(
        "prove_sluice_counterfactual",
        tank_id=tank_id,
        force_notch=force_notch,
        scenario_key=scenario_key,
    )


def _mcp_sar_state(tank_id: str) -> dict[str, Any]:
    """ADK tool wrapper calling wired MCP `get_sar_virtual_sensor_state`."""
    return invoke_mcp_tool("get_sar_virtual_sensor_state", tank_id=tank_id)


def _normalize_agent_id(agent_id: str) -> str:
    key = agent_id.strip().lower()
    if key in _AGENT_ALIASES:
        return _AGENT_ALIASES[key]
    valid = ", ".join([*TOPOLOGICAL_ORDER, ARBITRATOR_AGENT_ID])
    raise ValueError(f"Unknown A2A agent_id '{agent_id}'. Expected one of: {valid}")


def build_cascade_adk_agents(settings: Settings | None = None) -> dict[str, Agent]:
    """Construct genuine Google ADK 2.15 `Agent` definitions for all 6 tanks + CascadeArbitrator."""
    cfg = settings or get_settings()
    tank_agents: dict[str, Agent] = {}
    sub_agent_list: list[Agent] = []

    for spec in get_tank_specs_ordered():
        physics_note = (
            f"Gated collector regulator (Q_max={spec.sluice_q_max_m3s:.2f} m³/s, "
            f"{spec.sluice_notches} notches)."
            if spec.has_gated_spillway
            else (
                f"Minor DAD tank with ungated wana spillway and {spec.sluice_diameter_mm} mm sorowwa "
                f"(Ponrajah Q_max={spec.sluice_q_max_m3s:.3f} m³/s; CANNOT prevent 300 mm/24h cyclone spill)."
            )
        )
        agent = Agent(
            name=f"{spec.id}_govi_samithiya",
            model=cfg.model_primary,
            description=(
                f"Govi Samithiya stakeholder agent for {spec.name_en} ({spec.command_ha:.1f} ha command, "
                f"{spec.downstream_households} downstream households, "
                f"return flow {spec.return_flow_frac:.1%})."
            ),
            instruction=(
                f"You represent the {spec.govi_samithiya_en} for {spec.name_en} "
                f"({spec.name_si} / {spec.name_ta}) in the IWMI RR-48 Thirappane 6-tank cascade. "
                f"Capacity={spec.capacity_m3:,.0f} m³, hard Kattakaduwa ecological dead-storage "
                f"floor={spec.dead_storage_m3:,.0f} m³. {physics_note} Submit physically honest bids "
                f"and never request autonomous sluice actuation without HITL approval."
            ),
            tools=[
                _mcp_get_specs,
                _mcp_sluice_proof,
                _mcp_sar_state,
                _mcp_counterfactual,
            ],
        )
        tank_agents[spec.id] = agent
        sub_agent_list.append(agent)

    arbitrator = Agent(
        name=ARBITRATOR_AGENT_ID,
        model=cfg.model_arbitrator,
        description=(
            "Cascade Arbitrator reconciling upstream vs. downstream Govi Samithiya bids over the "
            "Thirappane 6-tank cascade and submitting converged bids to Google OR-Tools CP-SAT."
        ),
        instruction=(
            "You are the Ellanga Cascade Arbitrator for Sri Lanka's Thirappane 6-tank cascade. "
            "Mediate bounded 2-3 round negotiations between the 6 Govi Samithiya tank agents, "
            "enforce Ponrajah (1984) small-sluice honesty and Kattakaduwa dead-storage floors, "
            "invoke OR-Tools CP-SAT via MCP for mathematical verification, and ALWAYS lock plans "
            "in PENDING_HUMAN_APPROVAL for Irrigation Engineer / Govi Samithiya authorization."
        ),
        tools=[
            _mcp_get_specs,
            _mcp_sluice_proof,
            _mcp_water_balance,
            _mcp_optimize_cpsat,
            _mcp_counterfactual,
            _mcp_sar_state,
        ],
        sub_agents=sub_agent_list,
    )
    tank_agents[ARBITRATOR_AGENT_ID] = arbitrator
    return tank_agents


def build_agent_cards(base_url: str | None = None) -> dict[str, a2a_types.AgentCard]:
    """Construct genuine A2A v1.0 `AgentCard` protobufs for all 6 tanks + CascadeArbitrator."""
    cfg = get_settings()
    root_url = (base_url or cfg.a2a_base_url).rstrip("/")
    provider = a2a_types.AgentProvider(
        organization="Ellanga Thirappane Neuro-Symbolic Digital Twin",
        url=root_url,
    )
    capabilities = a2a_types.AgentCapabilities(
        streaming=True,
        push_notifications=False,
        extended_agent_card=True,
    )

    cards: dict[str, a2a_types.AgentCard] = {}
    for spec in get_tank_specs_ordered():
        tier_label = "Gated Collector Regulator" if spec.has_gated_spillway else "Minor DAD Ungated Tank"
        cards[spec.id] = a2a_types.AgentCard(
            name=f"{spec.govi_samithiya_en} ({spec.name_en})",
            description=(
                f"A2A v1.0 stakeholder agent for {spec.name_en} ({tier_label}; "
                f"FSL {spec.fsl_area_ha} ha, cap {spec.capacity_m3:,.0f} m³, "
                f"{spec.sluice_diameter_mm} mm sorowwa Q_max={spec.sluice_q_max_m3s:.3f} m³/s, "
                f"return flow {spec.return_flow_frac:.1%})."
            ),
            version="1.0.0",
            provider=provider,
            documentation_url=f"{root_url}/docs",
            supported_interfaces=[
                a2a_types.AgentInterface(
                    url=f"{root_url}/a2a/{spec.id}",
                    protocol_binding="JSONRPC",
                    protocol_version="1.0",
                )
            ],
            capabilities=capabilities,
            default_input_modes=["application/json", "text/plain"],
            default_output_modes=["application/json", "text/plain"],
            skills=[
                a2a_types.AgentSkill(
                    id=f"{spec.id}_stakeholder_bidding",
                    name="Govi Samithiya Water-Utility Bidding",
                    description=(
                        f"Computes typed TankBidProposal for {spec.name_en} grounded in "
                        f"Kattakaduwa dead-storage floor ({spec.dead_storage_m3:,.0f} m³), "
                        f"crop stage, bund fragility rho, and cascade return-flow coupling."
                    ),
                    tags=["a2a-v1", "govi-samithiya", "thirappane", spec.id, spec.tier],
                    examples=[
                        f"Propose Maha pre-release bid for {spec.name_en}",
                        f"Propose Yala Bethma hedge for {spec.name_en}",
                    ],
                ),
                a2a_types.AgentSkill(
                    id=f"{spec.id}_physics_self_audit",
                    name="Ponrajah Orifice & SAR State Verification",
                    description=(
                        f"Audits {spec.name_en} sorowwa hydraulic ceiling ({spec.sluice_q_max_m3s:.3f} m³/s) "
                        f"and 6-day Sentinel-1C/1D SAR weed-uncertainty state via wired MCP."
                    ),
                    tags=["ponrajah-1984", "sentinel-1-sar", "mcp-wired", spec.id],
                ),
            ],
        )

    cards[ARBITRATOR_AGENT_ID] = a2a_types.AgentCard(
        name="Ellanga Cascade Arbitrator",
        description=(
            "A2A v1.0 multi-tank arbitration supervisor orchestrating 6 Thirappane Govi Samithiya "
            "agents over bounded 2-3 round negotiation and verifying plans with OR-Tools CP-SAT."
        ),
        version="1.0.0",
        provider=provider,
        documentation_url=f"{root_url}/docs",
        supported_interfaces=[
            a2a_types.AgentInterface(
                url=f"{root_url}/a2a/{ARBITRATOR_AGENT_ID}",
                protocol_binding="JSONRPC",
                protocol_version="1.0",
            )
        ],
        capabilities=capabilities,
        default_input_modes=["application/json", "text/plain"],
        default_output_modes=["application/json", "text/plain"],
        skills=[
            a2a_types.AgentSkill(
                id="cascade_negotiation_arbitration",
                name="Bounded Upstream-Downstream Cascade Negotiation",
                description=(
                    "Reconciles 6 Govi Samithiya TankBidProposals in 2-3 bounded rounds across "
                    "Maha cyclone flood and Yala drought Bethma regimes."
                ),
                tags=["a2a-v1", "adk-2.15", "arbitrator", "thirappane"],
                examples=[
                    "Arbitrate Cyclone Ditwah 72h flood buffering across Thirappane cascade",
                    "Arbitrate Yala 2026 Bethma + OFC equitable water sharing",
                ],
            ),
            a2a_types.AgentSkill(
                id="cpsat_neuro_symbolic_verification",
                name="OR-Tools CP-SAT Symbolic Verification & HITL Lock",
                description=(
                    "Passes converged bids through wired MCP OR-Tools CP-SAT to verify Ponrajah caps, "
                    "Kattakaduwa dead storage, safe drawdown, crew routing, and counterfactual proofs "
                    "before locking PENDING_HUMAN_APPROVAL."
                ),
                tags=["or-tools", "cp-sat", "counterfactuals", "hitl"],
            ),
        ],
    )
    return cards


def get_agent_card(agent_id: str, base_url: str | None = None) -> dict[str, Any]:
    """Return a JSON-serializable A2A v1.0 AgentCard dict for any Thirappane tank or Arbitrator."""
    canonical = _normalize_agent_id(agent_id)
    card = build_agent_cards(base_url=base_url)[canonical]
    payload: dict[str, Any] = json_format.MessageToDict(card, preserving_proto_field_name=False)
    payload["agentId"] = canonical
    return payload


def list_agent_cards(base_url: str | None = None) -> list[dict[str, Any]]:
    """Return all 7 A2A v1.0 AgentCard JSON dicts (6 Thirappane tanks + CascadeArbitrator)."""
    cards = build_agent_cards(base_url=base_url)
    ordered_ids = [*TOPOLOGICAL_ORDER, ARBITRATOR_AGENT_ID]
    result: list[dict[str, Any]] = []
    for aid in ordered_ids:
        payload: dict[str, Any] = json_format.MessageToDict(cards[aid], preserving_proto_field_name=False)
        payload["agentId"] = aid
        result.append(payload)
    return result


class _LlmBidRationalesResponse(BaseModel):
    rationales: dict[str, str] = Field(
        description="Concise 1-sentence physics-grounded rationale per tank_id."
    )


class _LlmArbitratorSummaryResponse(BaseModel):
    summary: str = Field(
        description="Concise 2-sentence Cascade Arbitrator synthesis citing physics and equity."
    )


class NegotiationOutcome(BaseModel):
    """Complete traced output of bounded A2A negotiation + wired MCP CP-SAT verification."""

    rounds: list[NegotiationRound]
    optimization: CascadeOptimizationResult
    trace_ids: list[str] = Field(default_factory=list)
    llm_used: bool = False
    models_invoked: list[str] = Field(default_factory=list)
    mcp_tools_invoked: list[str] = Field(default_factory=list)


class CascadeNegotiationEngine:
    """Bounded 2-3 round Upstream vs. Downstream Govi Samithiya negotiation + CP-SAT verifier."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.tracer = get_tracer("ellanga.agents.cascade_mesh")
        self.adk_agents = build_cascade_adk_agents(self.settings)

    def _infer_crop_stage(
        self, spec: TankStaticSpec, state: TankDynamicState, regime: RegimeMode
    ) -> CropStage:
        if regime == "yala_drought":
            if state.fill_pct <= 30.0:
                return "fallow_yala"
            return "land_prep"
        if regime == "maha_cyclone":
            return "flowering" if spec.command_ha >= 20.0 else "vegetative"
        return "harvest" if state.fill_pct >= 90.0 else "flowering"

    def _compute_deterministic_bid(
        self,
        *,
        spec: TankStaticSpec,
        state: TankDynamicState,
        downstream_state: TankDynamicState | None,
        regime: RegimeMode,
        forecast_rain_24h_mm: float,
        round_num: int,
        ponrajah_proof: dict[str, Any] | None,
        cascade_mean_fill_pct: float,
    ) -> TankBidProposal:
        """Compute deterministic, physics-grounded Govi Samithiya bid (zero randomness)."""
        crop_stage = self._infer_crop_stage(spec, state, regime)
        max_sluice_24h = spec.sluice_q_max_m3s * 86_400.0
        usable_m3 = max(0.0, state.storage_m3 - spec.dead_storage_m3)
        headroom_m3 = max(0.0, spec.capacity_m3 - state.storage_m3)
        down_stressed_flood = downstream_state is not None and (
            downstream_state.freeboard_m < 0.75 or downstream_state.fill_pct >= 88.0
        )
        down_stressed_drought = downstream_state is not None and (
            downstream_state.fill_pct < state.fill_pct - 4.0
        )

        # Round concession factor: Round 1 = firm stakeholder opening; Round 2/3 = mediated compromise
        concession = 0.0 if round_num == 1 else (0.55 if round_num == 2 else 0.85)
        veto_flag = bool(
            state.bund_fragility_rho >= 0.55
            or state.seepage_severity in ("elevated", "critical")
            or state.fill_pct <= 22.0
        )

        if regime == "yala_drought":
            # Protect Kattakaduwa dead storage + minimum village hedge, yield surplus to tail-end equity
            base_floor_frac = 0.24 if round_num == 1 else (0.20 if round_num == 2 else 0.17)
            min_safe = max(spec.dead_storage_m3, round(spec.capacity_m3 * base_floor_frac, 1))
            scarcity_factor = max(1.0, (55.0 - state.fill_pct) / 15.0)
            mwv_lkr = round(26.0 * scarcity_factor * (1.0 - 0.12 * concession), 2)
            # In Round 2-3, relatively fuller tanks moderate Yala hedge so tail-end Bethma equity rises
            raw_hedge = max(0.0, round(spec.command_ha * 2_400.0 * (1.0 - 0.18 * concession), 1))
            if state.fill_pct > cascade_mean_fill_pct and down_stressed_drought and round_num >= 2:
                pre_offer = round(min(max_sluice_24h * 0.35 * concession, usable_m3 * 0.12), 1)
            else:
                pre_offer = round(min(max_sluice_24h * 0.15, usable_m3 * 0.05), 1)
            rationale = (
                f"Round {round_num} ({spec.govi_samithiya_en}): storage {state.fill_pct:.1f}% "
                f"(stage={crop_stage}, return flow={spec.return_flow_frac:.1%}); "
                f"protecting Kattakaduwa floor {spec.dead_storage_m3:,.0f} m³ and bidding "
                f"LKR {mwv_lkr:.1f}/m³ with Yala OFC/Bethma hedge {raw_hedge:,.0f} m³."
            )
        elif regime == "maha_cyclone":
            # Ground minor tank bids in Ponrajah 1984 small-sluice proof
            drain_pct = (
                float(ponrajah_proof.get("sluice_drain_pct_of_storm", 0.0))
                if ponrajah_proof is not None
                else 0.0
            )
            can_prevent = (
                bool(ponrajah_proof.get("can_sluice_prevent_spill", spec.has_gated_spillway))
                if ponrajah_proof
                else spec.has_gated_spillway
            )
            min_safe = max(spec.dead_storage_m3, round(spec.capacity_m3 * (0.68 - 0.08 * concession), 1))
            mwv_lkr = round(14.0 * (1.0 - 0.25 * concession) * (1.2 if spec.has_gated_spillway else 1.0), 2)
            if veto_flag:
                pre_offer = 0.0
                rationale = (
                    f"Round {round_num} VETO ({spec.govi_samithiya_en}): bund fragility "
                    f"rho={state.bund_fragility_rho:.2f} at {state.fill_pct:.1f}% fill; "
                    f"holding {spec.sluice_diameter_mm} mm sorowwa closed to avoid piping."
                )
            elif not can_prevent:
                # Minor tank honestly concedes small pipe cannot stop Ditwah; avoids futile downstream surge
                pre_offer = (
                    0.0
                    if (round_num >= 2 or down_stressed_flood)
                    else round(max_sluice_24h * 0.25, 1)
                )
                rationale = (
                    f"Round {round_num} ({spec.govi_samithiya_en}): Ponrajah proof confirms "
                    f"{spec.sluice_diameter_mm} mm sorowwa drains only {drain_pct:.1f}% of "
                    f"{forecast_rain_24h_mm:.0f} mm storm; prioritizing ungated wana spill "
                    f"warnings (freeboard {state.freeboard_m:.2f} m)."
                )
            else:
                # Thirappane gated collector offers substantial anticipatory flood buffering
                pre_offer = round(min(max_sluice_24h * (0.65 + 0.30 * concession), usable_m3 * 0.30), 1)
                rationale = (
                    f"Round {round_num} ({spec.govi_samithiya_en}): gated collector "
                    f"(Q_max={spec.sluice_q_max_m3s:.2f} m³/s) offering {pre_offer:,.0f} m³ "
                    f"anticipatory pre-release to absorb upstream cascade spill "
                    f"(current headroom {headroom_m3:,.0f} m³)."
                )
            raw_hedge = round(spec.capacity_m3 * 0.15, 1)
        else:
            # maha_moderate (including Aluth Divulwewa high-head seepage emergency)
            min_safe = max(spec.dead_storage_m3, round(spec.capacity_m3 * (0.76 - 0.06 * concession), 1))
            mwv_lkr = round(18.0 * (1.0 - 0.15 * concession), 2)
            if veto_flag:
                # High-fragility bund requests safe head-relief drawdown bounded by slope-stability limit
                pre_offer = (
                    0.0
                    if down_stressed_flood
                    else round(min(max_sluice_24h * 0.35, usable_m3 * 0.08), 1)
                )
                rationale = (
                    f"Round {round_num} SEEPAGE ALERT ({spec.govi_samithiya_en}): bund fragility "
                    f"rho={state.bund_fragility_rho:.2f} at {state.fill_pct:.1f}% fill; requesting "
                    f"sandbag crew & safe drawdown cap ({spec.max_safe_drawdown_m_per_day:.2f} m/day)."
                )
            else:
                offer_frac = 0.0 if down_stressed_flood else (0.20 + 0.25 * concession)
                pre_offer = round(min(max_sluice_24h * offer_frac, max(0.0, state.storage_m3 - min_safe)), 1)
                rationale = (
                    f"Round {round_num} ({spec.govi_samithiya_en}): fill {state.fill_pct:.1f}%, "
                    f"return flow {spec.return_flow_frac:.1%}, freeboard {state.freeboard_m:.2f} m; "
                    f"offering {pre_offer:,.0f} m³ coordinated release while conserving Maha harvest reserve."
                )
            raw_hedge = round(spec.capacity_m3 * 0.20, 1)

        return TankBidProposal(
            tank_id=spec.id,
            round_num=round_num,
            agent_id=f"{spec.id}_govi_samithiya",
            min_safe_storage_m3=min_safe,
            marginal_water_value_lkr_m3=mwv_lkr,
            pre_release_offer_m3=pre_offer,
            requested_yala_hedge_m3=raw_hedge,
            crop_stage=crop_stage,
            rationale_en=rationale,
            veto_flag=veto_flag,
        )

    def _extract_interaction_text(self, interaction: Any) -> str:
        text = getattr(interaction, "output_text", None)
        if isinstance(text, str) and text.strip():
            return text.strip()
        steps = getattr(interaction, "steps", None) or []
        parts: list[str] = []
        for step in steps:
            if getattr(step, "type", None) == "model_output":
                for item in getattr(step, "content", None) or []:
                    t = getattr(item, "text", None)
                    if isinstance(t, str) and t.strip():
                        parts.append(t.strip())
        return "\n".join(parts).strip()

    def _try_gemini_enrich_bids(
        self,
        *,
        bids: list[TankBidProposal],
        regime: RegimeMode,
        forecast_rain_24h_mm: float,
        round_num: int,
    ) -> tuple[list[TankBidProposal], str | None]:
        """Optionally enrich bid rationales with live `gemini-4-hydrogen` via Interactions API."""
        if not self.settings.has_live_gemini_key:
            return bids, None
        try:
            from google import genai

            client = genai.Client(api_key=self.settings.gemini_api_key)
            compact_bids = [
                {
                    "tank_id": b.tank_id,
                    "crop_stage": b.crop_stage,
                    "min_safe_storage_m3": b.min_safe_storage_m3,
                    "pre_release_offer_m3": b.pre_release_offer_m3,
                    "marginal_water_value_lkr_m3": b.marginal_water_value_lkr_m3,
                    "veto_flag": b.veto_flag,
                }
                for b in bids
            ]
            prompt = (
                f"Thirappane 6-tank cascade negotiation Round {round_num} (regime={regime}, "
                f"24h_rain={forecast_rain_24h_mm:.1f} mm). For each tank in {json.dumps(compact_bids)}, "
                f"return one concise, physically honest Govi Samithiya negotiation rationale sentence. "
                f"Never claim minor DAD tank sorowwa pipes can stop a 300 mm cyclone."
            )
            interaction = client.interactions.create(
                model=self.settings.model_primary,
                input=prompt,
                system_instruction=(
                    "You generate grounded Sri Lankan Govi Samithiya tank negotiation rationales "
                    "aligned with IWMI RR-48 and Ponrajah (1984) hydraulics."
                ),
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": _LlmBidRationalesResponse.model_json_schema(),
                },
                store=False,
                timeout=12.0,
            )
            raw = self._extract_interaction_text(interaction)
            parsed = _LlmBidRationalesResponse.model_validate_json(raw)
            updated: list[TankBidProposal] = []
            for bid in bids:
                llm_rat = parsed.rationales.get(bid.tank_id, "").strip()
                if llm_rat:
                    updated.append(bid.model_copy(update={"rationale_en": llm_rat[:320]}))
                else:
                    updated.append(bid)
            return updated, self.settings.model_primary
        except Exception:
            return bids, None

    def _try_gemini_arbitrator_summary(
        self,
        *,
        round_num: int,
        bids: list[TankBidProposal],
        regime: RegimeMode,
        forecast_rain_24h_mm: float,
        converged: bool,
        fallback_summary: str,
    ) -> tuple[str, str | None]:
        """Optionally synthesize arbitrator summary with `gemini-4-neon` (fallback to `gemini-4-hydrogen`)."""
        if not self.settings.has_live_gemini_key:
            return fallback_summary, None
        from google import genai

        client = genai.Client(api_key=self.settings.gemini_api_key)
        candidate_models = [self.settings.model_arbitrator]
        if self.settings.model_primary not in candidate_models:
            candidate_models.append(self.settings.model_primary)

        summary_payload = [
            {
                "tank_id": b.tank_id,
                "offer_m3": b.pre_release_offer_m3,
                "mwv_lkr": b.marginal_water_value_lkr_m3,
                "veto": b.veto_flag,
            }
            for b in bids
        ]
        prompt = (
            f"As Ellanga Cascade Arbitrator for Thirappane (Round {round_num}, regime={regime}, "
            f"24h_rain={forecast_rain_24h_mm:.1f} mm, converged={converged}), summarize these "
            f"6 Govi Samithiya bids in 2 concise sentences before CP-SAT verification: "
            f"{json.dumps(summary_payload)}"
        )
        for model_name in candidate_models:
            try:
                interaction = client.interactions.create(
                    model=model_name,
                    input=prompt,
                    system_instruction=(
                        "Be hydrologically rigorous. Minor DAD tank sorowwa pipes cannot stop cyclones; "
                        "OR-Tools CP-SAT verifies all plans and human approval is mandatory."
                    ),
                    response_format={
                        "type": "text",
                        "mime_type": "application/json",
                        "schema": _LlmArbitratorSummaryResponse.model_json_schema(),
                    },
                    store=False,
                    timeout=12.0,
                )
                raw = self._extract_interaction_text(interaction)
                parsed = _LlmArbitratorSummaryResponse.model_validate_json(raw)
                if parsed.summary.strip():
                    return parsed.summary.strip()[:500], model_name
            except Exception as exc:
                # Auto-fallback from gemini-4-neon to gemini-4-hydrogen on 403/404 or transient error
                err_str = str(exc)
                if model_name == self.settings.model_arbitrator and (
                    "403" in err_str or "404" in err_str or "NOT_FOUND" in err_str or "PERMISSION" in err_str
                ):
                    continue
                continue
        return fallback_summary, None

    def _deterministic_arbitrator_summary(
        self,
        *,
        round_num: int,
        bids: list[TankBidProposal],
        regime: RegimeMode,
        converged: bool,
        forecast_rain_24h_mm: float,
    ) -> str:
        veto_tanks = [b.tank_id for b in bids if b.veto_flag]
        total_offer = sum(b.pre_release_offer_m3 for b in bids)
        mean_mwv = sum(b.marginal_water_value_lkr_m3 for b in bids) / max(1, len(bids))
        veto_text = (
            f" Active safety vetoes on {', '.join(veto_tanks)} escalated to CP-SAT hard guards."
            if veto_tanks
            else " Zero unresolved bund-safety vetoes."
        )
        status_text = (
            "Bids converged; forwarding to OR-Tools CP-SAT via MCP for symbolic verification "
            "and PENDING_HUMAN_APPROVAL lock."
            if converged
            else "Concession delta remains >5%; requesting next bounded reconciliation round."
        )
        return (
            f"Cascade Arbitrator Round {round_num} ({regime}, {forecast_rain_24h_mm:.0f} mm/24h): "
            f"aggregate pre-release offer {total_offer:,.0f} m³, mean marginal water value "
            f"LKR {mean_mwv:.1f}/m³.{veto_text} {status_text}"
        )

    def run_negotiation(
        self,
        specs: Sequence[TankStaticSpec] | Mapping[TankId, TankStaticSpec],
        states: Sequence[TankDynamicState] | Mapping[TankId, TankDynamicState],
        forecast_rain_24h_mm: float,
        regime: RegimeMode,
        optimizer: CascadeOptimizer | None = None,
        *,
        available_crews: int = 2,
        max_rounds: int = 3,
        scenario_key: str = "cyclone_ditwah_72h",
    ) -> NegotiationOutcome:
        """Run bounded 2-3 round Govi Samithiya A2A negotiation + wired MCP CP-SAT verification."""
        _ = optimizer  # Verification always routes through wired MCP `optimize_cascade_cpsat`
        specs_map: dict[TankId, TankStaticSpec] = (
            dict(specs) if isinstance(specs, Mapping) else {s.id: s for s in specs}
        )
        states_map: dict[TankId, TankDynamicState] = (
            dict(states) if isinstance(states, Mapping) else {s.tank_id: s for s in states}
        )
        ordered_ids = [tid for tid in TOPOLOGICAL_ORDER if tid in specs_map and tid in states_map]
        bounded_rounds = max(2, min(3, int(max_rounds)))

        trace_ids: list[str] = []
        models_invoked: list[str] = []
        mcp_tools_invoked: list[str] = []
        llm_used = False

        with self.tracer.start_as_current_span("ellanga.cascade.negotiation") as root_span:
            root_trace = format_span_trace_id(root_span)
            trace_ids.append(root_trace)
            root_span.set_attribute("ellanga.regime", regime)
            root_span.set_attribute("ellanga.forecast_rain_24h_mm", float(forecast_rain_24h_mm))

            # Ground Maha cyclone minor-tank reasoning via real wired MCP Ponrajah physics proofs
            ponrajah_proofs: dict[TankId, dict[str, Any]] = {}
            if regime == "maha_cyclone":
                rain_arg = max(50.0, float(forecast_rain_24h_mm))
                for tid in ordered_ids:
                    ponrajah_proofs[tid] = invoke_mcp_tool(
                        "compute_small_sluice_physics_proof",
                        tank_id=tid,
                        storm_rain_mm_24h=rain_arg,
                    )
                mcp_tools_invoked.append("compute_small_sluice_physics_proof")

            mean_fill = sum(states_map[tid].fill_pct for tid in ordered_ids) / max(1, len(ordered_ids))
            rounds: list[NegotiationRound] = []
            prev_bids: list[TankBidProposal] = []

            for r_num in range(1, bounded_rounds + 1):
                with self.tracer.start_as_current_span(f"ellanga.negotiation.round_{r_num}") as r_span:
                    r_trace = format_span_trace_id(r_span)
                    if r_trace not in trace_ids:
                        trace_ids.append(r_trace)

                    round_bids: list[TankBidProposal] = []
                    for tid in ordered_ids:
                        spec = specs_map[tid]
                        st = states_map[tid]
                        down_st = states_map.get(spec.downstream_id) if spec.downstream_id else None
                        bid = self._compute_deterministic_bid(
                            spec=spec,
                            state=st,
                            downstream_state=down_st,
                            regime=regime,
                            forecast_rain_24h_mm=float(forecast_rain_24h_mm),
                            round_num=r_num,
                            ponrajah_proof=ponrajah_proofs.get(tid),
                            cascade_mean_fill_pct=mean_fill,
                        )
                        round_bids.append(bid)

                    # Enrich final/mediated round with live Gemini 4 Hydrogen when API key is live
                    if r_num == bounded_rounds or (r_num == 2 and bounded_rounds == 2):
                        round_bids, used_bid_model = self._try_gemini_enrich_bids(
                            bids=round_bids,
                            regime=regime,
                            forecast_rain_24h_mm=float(forecast_rain_24h_mm),
                            round_num=r_num,
                        )
                        if used_bid_model:
                            llm_used = True
                            if used_bid_model not in models_invoked:
                                models_invoked.append(used_bid_model)

                    has_veto = any(b.veto_flag for b in round_bids)
                    # Determine bounded convergence:
                    # - Never converge on Round 1 (guarantees >= 2 rounds of upstream/downstream mediation)
                    # - Converge on Round 2 if no unresolved veto and bid offer delta <= 20%; else Round 3
                    if r_num == 1:
                        converged = False
                    elif r_num >= bounded_rounds:
                        converged = True
                    else:
                        prev_total = sum(b.pre_release_offer_m3 for b in prev_bids)
                        curr_total = sum(b.pre_release_offer_m3 for b in round_bids)
                        rel_delta = abs(curr_total - prev_total) / max(1.0, prev_total, curr_total)
                        converged = (not has_veto) and (rel_delta <= 0.20)

                    fallback_summary = self._deterministic_arbitrator_summary(
                        round_num=r_num,
                        bids=round_bids,
                        regime=regime,
                        converged=converged,
                        forecast_rain_24h_mm=float(forecast_rain_24h_mm),
                    )
                    if converged:
                        arb_summary, used_arb_model = self._try_gemini_arbitrator_summary(
                            round_num=r_num,
                            bids=round_bids,
                            regime=regime,
                            forecast_rain_24h_mm=float(forecast_rain_24h_mm),
                            converged=converged,
                            fallback_summary=fallback_summary,
                        )
                        if used_arb_model:
                            llm_used = True
                            if used_arb_model not in models_invoked:
                                models_invoked.append(used_arb_model)
                    else:
                        arb_summary = fallback_summary

                    # Each tank sends a bid to the arbitrator + receives arbitrator broadcast (2 * N A2A msgs)
                    a2a_msg_count = len(round_bids) * 2
                    rounds.append(
                        NegotiationRound(
                            round_num=r_num,
                            bids=round_bids,
                            converged=converged,
                            arbitrator_summary=arb_summary,
                            a2a_message_count=a2a_msg_count,
                        )
                    )
                    prev_bids = round_bids
                    if converged:
                        break

            # Pass converged bids directly into OR-Tools CP-SAT via wired MCP tool
            with self.tracer.start_as_current_span("ellanga.negotiation.cpsat_mcp_verify") as cp_span:
                cp_trace = format_span_trace_id(cp_span)
                if cp_trace not in trace_ids:
                    trace_ids.append(cp_trace)

                opt_dict = invoke_mcp_tool(
                    "optimize_cascade_cpsat",
                    scenario_key=scenario_key,
                    regime=regime,
                    available_crews=available_crews,
                    forecast_rain_24h_mm=float(forecast_rain_24h_mm),
                    states_override=[states_map[tid].model_dump() for tid in ordered_ids],
                    bids_override=[b.model_dump() for b in rounds[-1].bids],
                )
                mcp_tools_invoked.append("optimize_cascade_cpsat")
                optimization = CascadeOptimizationResult.model_validate(opt_dict).model_copy(
                    update={
                        "hitl_status": "PENDING_HUMAN_APPROVAL",
                        "approved_by": None,
                        "approved_at_iso": None,
                    }
                )
                cp_span.set_attribute("ellanga.cpsat.status", optimization.solver_status)
                cp_span.set_attribute("ellanga.cpsat.solve_ms", optimization.solve_ms)

        return NegotiationOutcome(
            rounds=rounds,
            optimization=optimization,
            trace_ids=trace_ids,
            llm_used=llm_used,
            models_invoked=models_invoked,
            mcp_tools_invoked=mcp_tools_invoked,
        )


def get_tank_spec_by_id(tank_id: str) -> TankStaticSpec:
    """Lookup helper returning TankStaticSpec for a validated Thirappane tank_id."""
    canonical = _normalize_agent_id(tank_id)
    if canonical not in THIRAPPANE_TANKS:
        raise ValueError(f"'{tank_id}' is not a physical Thirappane tank")
    return THIRAPPANE_TANKS[cast(TankId, canonical)]
