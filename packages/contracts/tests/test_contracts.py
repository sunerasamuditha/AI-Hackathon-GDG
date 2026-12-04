from ellanga_contracts import (
    AlertBriefing,
    CascadeSnapshot,
    SeepageRubricResult,
    SignedEdgeTelemetry,
    TankStaticSpec,
)


def test_contracts_roundtrip() -> None:
    spec = TankStaticSpec(
        id="meegassegama",
        name_en="Meegassegama Wewa",
        name_si="මීගස්සේගම වැව",
        name_ta="மீகஸ்ஸேகம குளம்",
        tier="minor_dad",
        govi_samithiya_en="Meegassegama Govi Samithiya",
        upstream_ids=["bulankulama"],
        downstream_id="alisthana",
        fsl_area_ha=29.0,
        max_depth_m=3.64,
        capacity_m3=422_240.0,
        dead_storage_m3=42_224.0,
        catchment_km2=4.8,
        command_ha=48.0,
        sluice_diameter_mm=225,
        sluice_q_max_m3s=0.154,
        spill_crest_m=3.64,
        bund_crest_m=4.64,
        spill_width_m=18.0,
        return_flow_frac=0.125,
        lat=8.221,
        lon=80.526,
        downstream_households=115,
    )
    assert spec.id == "meegassegama"

    telem = SignedEdgeTelemetry(
        tank_id="meegassegama",
        device_id="esp32-meegassegama-01",
        seq_no=1,
        ts_epoch_ms=1764300000000,
        water_level_m=3.1,
        rainfall_mm_hr=24.5,
        toe_moisture_pct=68.0,
        hmac_sha256="a" * 64,
    )
    assert telem.seq_no == 1

    rubric = SeepageRubricResult(
        tank_id="meegassegama",
        p_active_piping=0.88,
        p_turbid_muddy_seepage=0.81,
        p_sluice_undermining=0.74,
        p_crest_overtopping=0.12,
        p_photo_audio_consistent=0.95,
        structural_urgency_0_4=3.6,
        sandbag_crew_priority_0_4=3.8,
        failure_mode="internal_piping",
        confidence=0.91,
        mutated_rho=0.85,
        recommended_action="Dispatch emergency sandbagging crew to south sorowwa toe.",
    )
    assert rubric.failure_mode == "internal_piping"

    alert = AlertBriefing(
        alert_id="alrt-1",
        tank_id="meegassegama",
        lang="ta",
        severity="critical",
        text="மீகஸ்ஸேகம குளம்: குளக்கட்டு நீர்க்கசிவு. 2 மணி நேரத்திற்குள் பாதுகாப்பான இடத்திற்கு செல்லுங்கள்.",
        word_count=12,
        estimated_seconds=6.0,
        lexical_audit_passed=True,
        semantic_fidelity_score=0.91,
        signed_sha256="b" * 64,
    )
    snap = CascadeSnapshot(
        virtual_clock_iso="2025-11-28T06:00:00+05:30",
        regime="maha_cyclone",
        scenario_name="Cyclone Ditwah 72h Replay",
        tanks_static=[spec],
        tanks_state=[],
        alerts=[alert],
    )
    assert snap.model_validate_json(snap.model_dump_json()).scenario_name == "Cyclone Ditwah 72h Replay"
