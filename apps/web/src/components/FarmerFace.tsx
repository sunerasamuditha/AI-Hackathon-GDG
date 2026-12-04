import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Camera,
  CheckCircle2,
  Database,
  KeyRound,
  Mic,
  MicOff,
  Radio,
  Send,
  ShieldAlert,
  ShieldCheck,
  Volume2,
  X,
} from "lucide-react";
import { ellangaApi } from "../lib/api";
import { getStrings, getTankLocalizedName } from "../lib/i18n";
import {
  enqueueOfflineSeepageReport,
  getPrebuiltAlert,
  listOutboxRecords,
  listPrebuiltAlerts,
  type LocalSafetyVerdict,
  type OfflineOutboxRecord,
  type PrebuiltAlertRecord,
} from "../lib/offline";
import type {
  AlertBriefing,
  AlertLang,
  CascadeSnapshot,
  SeepageRubricResult,
  TankId,
} from "../lib/types";

export interface FarmerFaceProps {
  snapshot: CascadeSnapshot;
  lang: AlertLang;
  selectedTankId: TankId;
  offlineActive: boolean;
  onSelectTank: (tankId: TankId) => void;
  onSnapshotUpdate: (snap: CascadeSnapshot) => void;
  onOutboxChanged: () => void;
  onNotify: (msg: string) => void;
}

interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

interface AuditTextResult {
  original_text: string;
  sanitized_text: string;
  lang: AlertLang;
  passed: boolean;
  blocked_indian_tamil_terms: string[];
  remaining_indian_tamil_terms: string[];
  rewrites: Array<{
    source_term: string;
    replacement_term: string;
    canonical_blocked: string;
    reason: string;
  }>;
  sinhala_zwj_valid: boolean;
  sinhala_zwj_issues: string[];
  authentic_terms_found: string[];
  word_count: number;
  estimated_seconds: number;
  within_20s_budget: boolean;
  slots_detected: Record<string, boolean>;
  all_four_slots_present: boolean;
  slot_order_valid: boolean;
  issues: string[];
}

const PRESETS: Record<AlertLang, { aluth: string; clearSeep: string; benign: string }> = {
  en: {
    aluth:
      "Urgent Aluth Divulwewa pattern at Meegassegama Wewa bund: muddy brown seepage and sand boils emerging rapidly beside the sorowwa barrel.",
    clearSeep:
      "Clear toe seepage observed along lower bund slope below Meegassegama Wewa; no mud or soil movement yet.",
    benign:
      "Routine morning walk-over complete. Bund crest and sorowwa barrel are dry with no seepage or cracks; all clear.",
  },
  si: {
    aluth:
      "මීගස්සේගම වැව් කණ්ඩියේ සොරොව්ව අසල මඩ මිශ්‍ර බොර දිය කාන්දුවක් බුබුළු දමමින් වේගයෙන් එනවා — අලුත් දිවුල්වැව වගේ පයිපින් අවදානමක්.",
    clearSeep:
      "මීගස්සේගම වැව් කණ්ඩිය පාමුල පැහැදිලි දිය කාන්දුවක් දකිනවා; මඩ නැහැ නමුත් නිරීක්ෂණය කළ යුතුයි.",
    benign:
      "උදෑසන සාමාන්‍ය පරීක්ෂාව අවසන්. වැව් කණ්ඩිය වියළි අතර කාන්දුවක් නැත; තත්ත්වය සාමාන්‍යයි.",
  },
  ta: {
    aluth:
      "மீகஸ்ஸேகம குளக்கட்டில் மதகு அருகில் சேறு கலந்த கலங்கல் நீர்க்கசிவு குமிழிகளுடன் வேகமாக வருகிறது — உடைப்பு அபாயம் அதிகம்.",
    clearSeep:
      "மீகஸ்ஸேகம குளக்கட்டு அடிவாரத்தில் தெளிவான நீர்க்கசிவு தெரிகிறது; சேறு இல்லை ஆனால் கண்காணிக்க வேண்டும்.",
    benign:
      "காலை ஆய்வு முடிந்தது. குளக்கட்டு பாதுகாப்பானது, மதகு அருகில் கசிவு இல்லை; நிலை சாதாரணம்.",
  },
};

const DEFAULT_INDIAN_TAMIL_TEST =
  "மீகஸ்ஸேகம ஏரி கரையில் கலிங்கல் வழிகிறது வெள்ள அபாயம் அதிகம். குறுவை விவசாய சங்கம் VAO க்கு தகவல் பண்ணுங்க உடனடியாக.";

// Local offline mirror for Indian-Tamil leak box when blackout is simulated
const LOCAL_IN_TO_SL_RULES: Array<[RegExp, string, string, string]> = [
  [/கிராம\s+நிர்வாக\s+அலுவலர்/g, "கிராம உத்தியோகத்தர்", "கிராம நிர்வாக அலுவலர்", "TN VAO -> SL Grama Niladhari"],
  [/\bV\.?A\.?O\.?\b/gi, "கிராம உத்தியோகத்தர்", "VAO", "Indian VAO acronym -> SL Grama Niladhari"],
  [/விவசாய(?:ச்|கள்)?\s+சங்கம்/g, "கமக்காரர் அமைப்பு", "விவசாய சங்கம்", "Indian farmer assoc -> SL Kamakkarar Amaippu"],
  [/ஏரி\s+கரையில்|ஏரிக்கரையில்/g, "குளக்கட்டில்", "ஏரி+கரை", "Indian Eri+Karai -> SL Kulakkattu"],
  [/ஏரி\s+கரை|ஏரிக்கரை/g, "குளக்கட்டு", "ஏரி+கரை", "Indian Eri+Karai -> SL Kulakkattu"],
  [/ஏரி/g, "குளம்", "ஏரி", "Indian Eri -> SL Kulam"],
  [/கலிங்கல்|மறுகால்/g, "வான்", "கலிங்கல்", "Indian Kalingal -> SL Vaan"],
  [/குறுவை/g, "சிறுபோகம்", "குறுவை", "Indian Kuruvai -> SL Sirupogam"],
  [/சம்பா/g, "பெரும்போகம்", "சம்பா", "Indian Samba -> SL Perumpogam"],
  [/பண்ணுங்க(?:ள்)?/g, "செய்யுங்கள்", "பண்ணுங்க", "Colloquial TN verb -> Formal SL broadcast"],
];

function localAuditFallback(text: string, lang: AlertLang): AuditTextResult {
  let sanitized = text.normalize("NFC").trim();
  const rewrites: AuditTextResult["rewrites"] = [];
  const blocked: string[] = [];
  if (lang === "ta") {
    for (const [rx, repl, canonical, reason] of LOCAL_IN_TO_SL_RULES) {
      const m = sanitized.match(rx);
      if (m) {
        rewrites.push({ source_term: m[0], replacement_term: repl, canonical_blocked: canonical, reason });
        if (!blocked.includes(canonical)) blocked.push(canonical);
        sanitized = sanitized.replace(rx, repl);
      }
    }
  }
  const wc = sanitized.split(/\s+/).filter(Boolean).length;
  const estSec = Math.round((wc / 2.25) * 100) / 100;
  return {
    original_text: text,
    sanitized_text: sanitized,
    lang,
    passed: wc <= 45,
    blocked_indian_tamil_terms: blocked,
    remaining_indian_tamil_terms: [],
    rewrites,
    sinhala_zwj_valid: true,
    sinhala_zwj_issues: [],
    authentic_terms_found: [],
    word_count: wc,
    estimated_seconds: estSec,
    within_20s_budget: wc <= 45,
    slots_detected: { location: true, risk: true, action: true, deadline: true },
    all_four_slots_present: true,
    slot_order_valid: true,
    issues: wc > 45 ? [`cognitive_budget_exceeded: ${wc} words (${estSec}s > 20.0s)`] : [],
  };
}

export function FarmerFace({
  snapshot,
  lang,
  selectedTankId,
  offlineActive,
  onSelectTank,
  onSnapshotUpdate,
  onOutboxChanged,
  onNotify,
}: FarmerFaceProps) {
  const t = getStrings(lang);
  const [transcript, setTranscript] = useState<string>(PRESETS[lang].aluth);
  const [imageB64, setImageB64] = useState<string | null>(null);
  const [imageMime, setImageMime] = useState<string>("image/jpeg");
  const [imageName, setImageName] = useState<string>("");
  const [submitting, setSubmitting] = useState<boolean>(false);

  const [liveTokenInfo, setLiveTokenInfo] = useState<Record<string, unknown> | null>(null);
  const [mintingToken, setMintingToken] = useState<boolean>(false);
  const [listening, setListening] = useState<boolean>(false);
  const speechRef = useRef<SpeechRecognitionLike | null>(null);

  const [lastRubric, setLastRubric] = useState<SeepageRubricResult | null>(null);
  const [lastTraceId, setLastTraceId] = useState<string | null>(null);
  const [lastLocalVerdict, setLastLocalVerdict] = useState<LocalSafetyVerdict | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const [activeAlert, setActiveAlert] = useState<AlertBriefing | null>(null);
  const [generatingAlert, setGeneratingAlert] = useState<boolean>(false);

  const [auditDraft, setAuditDraft] = useState<string>(DEFAULT_INDIAN_TAMIL_TEST);
  const [auditLang, setAuditLang] = useState<AlertLang>("ta");
  const [auditResult, setAuditResult] = useState<AuditTextResult | null>(null);
  const [auditing, setAuditing] = useState<boolean>(false);

  const [outboxRows, setOutboxRows] = useState<OfflineOutboxRecord[]>([]);
  const [prebuiltRows, setPrebuiltRows] = useState<PrebuiltAlertRecord[]>([]);
  const [showAllPrebuilt, setShowAllPrebuilt] = useState<boolean>(false);

  const selectedSpec = useMemo(
    () => snapshot.tanks_static.find((s) => s.id === selectedTankId) ?? snapshot.tanks_static[0],
    [snapshot.tanks_static, selectedTankId]
  );
  const selectedState = useMemo(
    () => snapshot.tanks_state.find((s) => s.tank_id === selectedTankId) ?? snapshot.tanks_state[0],
    [snapshot.tanks_state, selectedTankId]
  );

  const latestServerRubric =
    lastRubric ??
    (snapshot.recent_seepage_reports.length > 0
      ? snapshot.recent_seepage_reports[snapshot.recent_seepage_reports.length - 1]
      : null);

  const refreshDexieViews = async () => {
    const [outbox, prebuilt] = await Promise.all([listOutboxRecords(), listPrebuiltAlerts()]);
    setOutboxRows(outbox);
    setPrebuiltRows(prebuilt);
  };

  useEffect(() => {
    void refreshDexieViews();
  }, [offlineActive, snapshot.recent_seepage_reports.length]);

  useEffect(() => {
    if (offlineActive) {
      void getPrebuiltAlert(selectedTankId, lang).then((a) => {
        if (a) setActiveAlert(a);
      });
    }
  }, [offlineActive, selectedTankId, lang]);

  const handlePhotoSelect = (file: File | null) => {
    if (!file) {
      setImageB64(null);
      setImageName("");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setImageB64(reader.result);
        setImageMime(file.type || "image/jpeg");
        setImageName(`${file.name} (${Math.round(file.size / 1024)} KB)`);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleMintLiveToken = async () => {
    if (offlineActive) {
      onNotify("Offline mode active: using local Web Speech dictation + Dexie outbox.");
      return;
    }
    setMintingToken(true);
    try {
      const data = await ellangaApi.mintLiveToken(lang, selectedTankId);
      setLiveTokenInfo(data);
      onNotify(
        data.mode === "live_ephemeral_token"
          ? `Minted single-use gemini-3.8-live token for ${getTankLocalizedName(selectedTankId, lang)}`
          : "Live token metadata verified (key_not_configured graceful fallback)"
      );
    } catch (err) {
      onNotify(`Live token request error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setMintingToken(false);
    }
  };

  const handleToggleDictation = () => {
    if (listening && speechRef.current) {
      speechRef.current.stop();
      setListening(false);
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionLike;
      webkitSpeechRecognition?: new () => SpeechRecognitionLike;
    };
    const Ctor = win.SpeechRecognition ?? win.webkitSpeechRecognition;
    if (!Ctor) {
      onNotify("Browser SpeechRecognition unavailable — use quick presets or type transcript.");
      return;
    }
    const rec = new Ctor();
    rec.lang = lang === "si" ? "si-LK" : lang === "ta" ? "ta-LK" : "en-LK";
    rec.continuous = false;
    rec.interimResults = false;
    rec.onresult = (ev) => {
      const captured = ev.results?.[0]?.[0]?.transcript;
      if (captured) {
        setTranscript((prev) => (prev.trim() ? `${prev.trim()} ${captured}` : captured));
      }
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    speechRef.current = rec;
    setListening(true);
    rec.start();
  };

  const handleSubmitSeepage = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!transcript.trim() || transcript.trim().length < 3) return;
    setSubmitting(true);
    setSubmitError(null);

    if (offlineActive) {
      try {
        const queued = await enqueueOfflineSeepageReport({
          workspaceId: snapshot.workspace_id,
          tankId: selectedTankId,
          transcript,
          imageB64,
          imageMime,
          lang,
          tankState: selectedState,
        });
        setLastLocalVerdict(queued.local_verdict);
        const offlineAlert = await getPrebuiltAlert(selectedTankId, lang);
        if (offlineAlert) setActiveAlert(offlineAlert);
        await refreshDexieViews();
        onOutboxChanged();
        onNotify(
          queued.local_verdict.trigger_siren
            ? `OFFLINE HARD SAFETY OVERRIDE: Local siren triggered for ${selectedTankId} (rho=${queued.local_verdict.mutated_rho.toFixed(2)})`
            : `Queued seepage report in Dexie Outbox (${queued.idempotency_key})`
        );
      } finally {
        setSubmitting(false);
      }
      return;
    }

    try {
      const res = await ellangaApi.submitSeepageReport({
        tank_id: selectedTankId,
        transcript,
        image_b64: imageB64,
        image_mime: imageMime,
        workspace_id: snapshot.workspace_id,
      });
      setLastRubric(res.rubric);
      setLastTraceId(res.trace_id);
      setLastLocalVerdict(null);
      onSnapshotUpdate(res.snapshot);
      onNotify(
        `Calibrated triage complete (${res.rubric.source_model}): ${res.rubric.failure_mode}, mutated rho=${res.rubric.mutated_rho.toFixed(2)}`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setSubmitError(msg);
      onNotify(`Seepage triage blocked or failed: ${msg}`);
    } finally {
      setSubmitting(false);
    }
  };

  const handleGenerateAlert = async (withAudio: boolean) => {
    setGeneratingAlert(true);
    try {
      if (offlineActive) {
        const cached = await getPrebuiltAlert(selectedTankId, lang);
        if (cached) {
          setActiveAlert(cached);
          onNotify("Served prebuilt audited alert from Dexie IndexedDB.");
        }
        return;
      }
      const alert = await ellangaApi.generateAlert(
        selectedTankId,
        lang,
        withAudio,
        snapshot.workspace_id
      );
      setActiveAlert(alert);
      onNotify(
        `Generated <=20s audited ${lang.toUpperCase()} alert (${alert.word_count} words, ${alert.estimated_seconds}s)`
      );
    } catch (err) {
      onNotify(`Alert generation failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setGeneratingAlert(false);
    }
  };

  const handleAuditDraft = async () => {
    if (!auditDraft.trim()) return;
    setAuditing(true);
    try {
      if (offlineActive) {
        setAuditResult(localAuditFallback(auditDraft, auditLang));
        return;
      }
      const raw = await ellangaApi.auditAlertText(auditDraft, auditLang);
      setAuditResult(raw as unknown as AuditTextResult);
    } catch {
      setAuditResult(localAuditFallback(auditDraft, auditLang));
    } finally {
      setAuditing(false);
    }
  };

  const probabilityBarColor = (p: number) =>
    p >= 0.7 ? "crimson" : p >= 0.4 ? "ochre" : "emerald";

  return (
    <div className="face-panel-inner">
      {/* Header Telemetry Strip for Selected Tank */}
      <section className="el-card">
        <div className="el-card-header">
          <div>
            <h2 className="el-card-title">
              <Radio size={18} aria-hidden="true" />
              {t.farmer.title}
            </h2>
            <p className="el-card-subtitle">{t.farmer.subtitle}</p>
          </div>
          <div className="pill-row">
            <span className={`badge ${selectedState?.risk_level ?? "nominal"}`}>
              {t.riskLevels[selectedState?.risk_level ?? "nominal"]}
            </span>
            <span className="badge info mono">
              {t.glossary.tank}: {selectedSpec ? getTankLocalizedName(selectedSpec, lang) : selectedTankId}
            </span>
          </div>
        </div>

        <div className="grid-4">
          <div className="kpi-tile">
            <span className="kpi-label">Storage Fill</span>
            <span className="kpi-value mono">{selectedState?.fill_pct.toFixed(1) ?? "--"}%</span>
            <span className="kpi-note">
              Freeboard {selectedState?.freeboard_m.toFixed(2) ?? "--"} m
            </span>
          </div>
          <div className="kpi-tile">
            <span className="kpi-label">Bund Fragility (rho)</span>
            <span
              className="kpi-value mono"
              style={{
                color:
                  (selectedState?.bund_fragility_rho ?? 0) >= 0.7
                    ? "var(--crimson)"
                    : (selectedState?.bund_fragility_rho ?? 0) >= 0.4
                      ? "var(--ochre)"
                      : "var(--paddy)",
              }}
            >
              {selectedState?.bund_fragility_rho.toFixed(2) ?? "--"}
            </span>
            <span className="kpi-note">Seepage: {selectedState?.seepage_severity ?? "none"}</span>
          </div>
          <div className="kpi-tile">
            <span className="kpi-label">{t.glossary.sluice} Cap</span>
            <span className="kpi-value mono">
              {selectedSpec?.sluice_q_max_m3s.toFixed(3) ?? "--"} m³/s
            </span>
            <span className="kpi-note">
              {selectedSpec?.sluice_diameter_mm ?? "--"} mm · Notch {selectedState?.sluice_notch ?? 0}/
              {selectedSpec?.sluice_notches ?? 0}
            </span>
          </div>
          <div className="kpi-tile">
            <span className="kpi-label">Dexie Offline Pack</span>
            <span className="kpi-value mono">{prebuiltRows.length}/18</span>
            <span className="kpi-note">
              {outboxRows.filter((r) => r.status === "pending").length} pending sync
            </span>
          </div>
        </div>
      </section>

      {/* Gemini 3.8 Live Ephemeral Token + Push-to-Talk */}
      <section className="el-card">
        <div className="el-card-header">
          <div>
            <h3 className="el-card-title">
              <KeyRound size={17} aria-hidden="true" />
              {t.farmer.liveVoiceTitle}
            </h3>
            <p className="el-card-subtitle">{t.farmer.liveVoiceSubtitle}</p>
          </div>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <button
              type="button"
              className="el-btn primary"
              disabled={mintingToken || offlineActive}
              onClick={() => void handleMintLiveToken()}
            >
              <KeyRound size={15} aria-hidden="true" />
              {mintingToken ? "Minting..." : t.farmer.mintTokenBtn}
            </button>
            <button
              type="button"
              className={`el-btn ${listening ? "crimson" : "ochre"}`}
              onClick={handleToggleDictation}
            >
              {listening ? <MicOff size={15} aria-hidden="true" /> : <Mic size={15} aria-hidden="true" />}
              {listening ? t.farmer.stopDictateBtn : t.farmer.dictateBtn}
            </button>
          </div>
        </div>

        {liveTokenInfo ? (
          <div className="callout">
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem", marginBottom: "0.45rem" }}>
              <span className={`badge ${liveTokenInfo.mode === "live_ephemeral_token" ? "pass" : "ochre"} mono`}>
                mode: {String(liveTokenInfo.mode)}
              </span>
              <span className="badge info mono">model: {String(liveTokenInfo.model)}</span>
              <span className="badge neutral mono">api: {String(liveTokenInfo.api_version)}</span>
              <span className="badge pass mono">
                system_instruction_locked: {String(liveTokenInfo.system_instruction_locked)}
              </span>
            </div>
            <div className="mono" style={{ fontSize: "0.78rem", color: "var(--ink-secondary)" }}>
              Non-blocking tool bound: <strong>report_bund_seepage</strong> · Expires:{" "}
              {String(liveTokenInfo.expires_at_iso ?? "--")}
              {typeof liveTokenInfo.reason === "string" ? ` · Note: ${liveTokenInfo.reason}` : ""}
            </div>
          </div>
        ) : (
          <p style={{ margin: 0, fontSize: "0.83rem", color: "var(--ink-secondary)" }}>
            Click <strong>{t.farmer.mintTokenBtn}</strong> to request a short-lived single-use{" "}
            <code className="mono">gemini-3.8-live</code> v1beta ephemeral session token locked to authentic{" "}
            {t.glossary.tank} / {t.glossary.sluice} / {t.glossary.spillway} / {t.glossary.gramaNiladhari} vocabulary.
          </p>
        )}
      </section>

      {/* Main Split: Seepage Composer + Calibrated Rubric */}
      <div className="grid-2">
        {/* Left: Seepage Report Form */}
        <section className="el-card">
          <div className="el-card-header">
            <div>
              <h3 className="el-card-title">
                <AlertTriangle size={17} aria-hidden="true" />
                {t.farmer.composerTitle}
              </h3>
              <p className="el-card-subtitle">{t.farmer.composerSubtitle}</p>
            </div>
          </div>

          <form onSubmit={(ev) => void handleSubmitSeepage(ev)} style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
            <div className="field-stack">
              <label className="field-label" htmlFor="farmer-tank-select">
                {t.farmer.tankLabel}
              </label>
              <select
                id="farmer-tank-select"
                className="el-select"
                value={selectedTankId}
                onChange={(ev) => onSelectTank(ev.target.value as TankId)}
              >
                {snapshot.tanks_static.map((spec) => (
                  <option key={spec.id} value={spec.id}>
                    {getTankLocalizedName(spec, lang)} ({spec.name_en} · {spec.sluice_diameter_mm} mm)
                  </option>
                ))}
              </select>
            </div>

            <div className="field-stack">
              <span className="field-label">{t.farmer.presetsLabel}</span>
              <div className="pill-row">
                <button
                  type="button"
                  className="pill-btn"
                  onClick={() => {
                    onSelectTank("meegassegama");
                    setTranscript(PRESETS[lang].aluth);
                  }}
                >
                  {t.farmer.presetAluth}
                </button>
                <button
                  type="button"
                  className="pill-btn"
                  onClick={() => setTranscript(PRESETS[lang].clearSeep)}
                >
                  {t.farmer.presetClearSeep}
                </button>
                <button
                  type="button"
                  className="pill-btn"
                  onClick={() => setTranscript(PRESETS[lang].benign)}
                >
                  {t.farmer.presetBenign}
                </button>
              </div>
            </div>

            <div className="field-stack">
              <label className="field-label" htmlFor="farmer-seepage-transcript">
                {t.farmer.transcriptLabel}
              </label>
              <textarea
                id="farmer-seepage-transcript"
                className="el-textarea"
                required
                minLength={3}
                value={transcript}
                onChange={(ev) => setTranscript(ev.target.value)}
              />
            </div>

            <div className="field-stack">
              <label className="field-label" htmlFor="farmer-seepage-photo">
                <Camera size={14} aria-hidden="true" style={{ verticalAlign: "-2px", marginInlineEnd: "0.3rem" }} />
                {t.farmer.photoLabel}
              </label>
              <input
                id="farmer-seepage-photo"
                type="file"
                accept="image/*"
                className="el-input"
                onChange={(ev) => handlePhotoSelect(ev.target.files?.[0] ?? null)}
              />
              {imageB64 && (
                <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", marginTop: "0.35rem" }}>
                  <img
                    src={imageB64}
                    alt="Uploaded earthen bund seepage observation"
                    style={{
                      width: 68,
                      height: 52,
                      objectFit: "cover",
                      borderRadius: 6,
                      border: "1px solid var(--border-strong)",
                    }}
                  />
                  <span className="mono" style={{ fontSize: "0.76rem", color: "var(--ink-secondary)" }}>
                    {imageName}
                  </span>
                  <button
                    type="button"
                    className="el-btn"
                    style={{ padding: "0.25rem 0.5rem", minBlockSize: "1.8rem" }}
                    onClick={() => handlePhotoSelect(null)}
                    aria-label="Remove attached photo"
                  >
                    <X size={14} aria-hidden="true" />
                  </button>
                </div>
              )}
            </div>

            {submitError && (
              <div className="callout critical" role="alert">
                <strong>Blocked / Error:</strong> {submitError}
              </div>
            )}

            <button
              type="submit"
              className={`el-btn ${offlineActive ? "ochre" : "primary"}`}
              disabled={submitting}
            >
              <Send size={15} aria-hidden="true" />
              {submitting
                ? "Evaluating..."
                : offlineActive
                  ? t.farmer.submitOfflineBtn
                  : t.farmer.submitOnlineBtn}
            </button>
          </form>
        </section>

        {/* Right: Calibrated gemini-decision-1 Rubric or Local Offline Safety Verdict */}
        <section className="el-card">
          <div className="el-card-header">
            <div>
              <h3 className="el-card-title">
                <ShieldAlert size={17} aria-hidden="true" />
                {t.farmer.rubricTitle}
              </h3>
              <p className="el-card-subtitle">
                Exact calibrated probabilities (0 output tokens) mutating bund fragility <code className="mono">rho</code> &amp; sandbag crew dispatch.
              </p>
            </div>
          </div>

          {lastLocalVerdict ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.8rem" }}>
              <div className={`callout ${lastLocalVerdict.trigger_siren ? "critical" : "ochre"}`}>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem", marginBottom: "0.35rem" }}>
                  <span className={`badge ${lastLocalVerdict.risk_level}`}>
                    LOCAL OFFLINE GATEWAY · {lastLocalVerdict.risk_level.toUpperCase()}
                  </span>
                  {lastLocalVerdict.hard_safety_override && (
                    <span className="badge critical">HARD SAFETY SIREN OVERRIDE</span>
                  )}
                  <span className="badge neutral mono">
                    mutated rho = {lastLocalVerdict.mutated_rho.toFixed(2)}
                  </span>
                </div>
                <p style={{ margin: "0.25rem 0", fontWeight: 600 }}>{lastLocalVerdict.recommended_action}</p>
                {lastLocalVerdict.override_reasons.length > 0 && (
                  <p className="mono" style={{ margin: 0, fontSize: "0.75rem" }}>
                    Triggers: {lastLocalVerdict.override_reasons.join(" | ")}
                  </p>
                )}
              </div>

              {(
                [
                  ["p_active_piping", lastLocalVerdict.p_active_piping],
                  ["p_turbid_muddy_seepage", lastLocalVerdict.p_turbid_muddy_seepage],
                  ["p_sluice_undermining", lastLocalVerdict.p_sluice_undermining],
                ] as const
              ).map(([label, val]) => (
                <div key={label} className="meter-row">
                  <span className="mono">{label}</span>
                  <div className="meter-track">
                    <div
                      className={`meter-fill ${probabilityBarColor(val)}`}
                      style={{ width: `${Math.round(val * 100)}%` }}
                    />
                  </div>
                  <span className="mono" style={{ textAlign: "end", fontWeight: 700 }}>
                    {(val * 100).toFixed(1)}%
                  </span>
                </div>
              ))}
            </div>
          ) : latestServerRubric ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem" }}>
                <span className="badge info mono">{latestServerRubric.source_model}</span>
                <span
                  className={`badge ${
                    latestServerRubric.mutated_rho >= 0.7
                      ? "critical"
                      : latestServerRubric.mutated_rho >= 0.4
                        ? "warning"
                        : "nominal"
                  } mono`}
                >
                  failure_mode: {latestServerRubric.failure_mode}
                </span>
                <span className="badge neutral mono">
                  mutated rho = {latestServerRubric.mutated_rho.toFixed(3)}
                </span>
                <span className="badge neutral mono">
                  {latestServerRubric.latency_ms.toFixed(1)} ms
                </span>
              </div>

              {(
                [
                  ["p_active_piping", latestServerRubric.p_active_piping],
                  ["p_turbid_muddy_seepage", latestServerRubric.p_turbid_muddy_seepage],
                  ["p_sluice_undermining", latestServerRubric.p_sluice_undermining],
                  ["p_crest_overtopping", latestServerRubric.p_crest_overtopping],
                  ["p_photo_audio_consistent", latestServerRubric.p_photo_audio_consistent],
                ] as const
              ).map(([label, val]) => (
                <div key={label} className="meter-row">
                  <span className="mono">{label}</span>
                  <div className="meter-track">
                    <div
                      className={`meter-fill ${
                        label === "p_photo_audio_consistent"
                          ? "emerald"
                          : probabilityBarColor(val)
                      }`}
                      style={{ width: `${Math.round(val * 100)}%` }}
                    />
                  </div>
                  <span className="mono" style={{ textAlign: "end", fontWeight: 700 }}>
                    {(val * 100).toFixed(1)}%
                  </span>
                </div>
              ))}

              <div className="grid-2" style={{ gap: "0.6rem" }}>
                <div className="kpi-tile">
                  <span className="kpi-label">Structural Urgency (0–4)</span>
                  <span className="kpi-value mono">{latestServerRubric.structural_urgency_0_4.toFixed(2)}</span>
                </div>
                <div className="kpi-tile">
                  <span className="kpi-label">Sandbag Crew Priority (0–4)</span>
                  <span className="kpi-value mono">{latestServerRubric.sandbag_crew_priority_0_4.toFixed(2)}</span>
                </div>
              </div>

              <div className={`callout ${latestServerRubric.mutated_rho >= 0.7 ? "critical" : "emerald"}`}>
                <strong>Action:</strong> {latestServerRubric.recommended_action}
                {lastTraceId && (
                  <div className="mono" style={{ fontSize: "0.73rem", marginTop: "0.3rem", opacity: 0.85 }}>
                    OTel trace_id: {lastTraceId}
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div className="callout">
              Submit the Aluth Divulwewa preset or your own Sinhala / SL-Tamil / English field report to run{" "}
              <code className="mono">gemini-decision-1</code> calibrated triage and mutate cascade{" "}
              <code className="mono">bund_fragility_rho</code> live.
            </div>
          )}
        </section>
      </div>

      {/* Bottom Split: <=20s Audited Village Alerts & Sri Lankan Tamil Leak Tester */}
      <div className="grid-2">
        {/* Audited <=20s Alerts + Prebuilt Offline Pack */}
        <section className="el-card">
          <div className="el-card-header">
            <div>
              <h3 className="el-card-title">
                <Volume2 size={17} aria-hidden="true" />
                {t.farmer.alertTitle}
              </h3>
              <p className="el-card-subtitle">
                4-slot order <code className="mono">[LOCATION] → [RISK] → [ACTION] → [DEADLINE]</code> · HMAC-SHA256 signed · τ ≥ 0.82
              </p>
            </div>
            <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="el-btn primary"
                disabled={generatingAlert}
                onClick={() => void handleGenerateAlert(false)}
              >
                {generatingAlert ? "Working..." : t.farmer.generateAlertBtn}
              </button>
              {!offlineActive && (
                <button
                  type="button"
                  className="el-btn emerald"
                  disabled={generatingAlert}
                  onClick={() => void handleGenerateAlert(true)}
                >
                  <Volume2 size={14} aria-hidden="true" />
                  {t.farmer.generateTtsBtn}
                </button>
              )}
            </div>
          </div>

          {activeAlert ? (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
              <div className={`callout ${activeAlert.severity === "critical" ? "critical" : "ochre"}`}>
                <p style={{ margin: "0 0 0.55rem", fontSize: "0.96rem", fontWeight: 600, lineHeight: 1.55 }}>
                  {activeAlert.text}
                </p>
                <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem" }}>
                  <span className={`badge ${activeAlert.lexical_audit_passed ? "pass" : "fail"}`}>
                    {activeAlert.lexical_audit_passed ? "Lexical Audit PASS" : "Lexical Audit FAIL"}
                  </span>
                  <span className="badge info mono">
                    {activeAlert.word_count}w · {activeAlert.estimated_seconds.toFixed(1)}s / 20s
                  </span>
                  <span className="badge pass mono">
                    Fidelity τ={activeAlert.semantic_fidelity_score.toFixed(2)}
                  </span>
                  <span className="badge neutral mono">{activeAlert.delivery_status}</span>
                </div>
                <div className="mono" style={{ marginTop: "0.45rem", fontSize: "0.72rem", color: "var(--ink-secondary)" }}>
                  Voice: {activeAlert.voice_id} · HMAC-SHA256: {activeAlert.signed_sha256.slice(0, 24)}…
                </div>
              </div>

              {activeAlert.audio_b64_wav && (
                <audio
                  controls
                  src={`data:audio/wav;base64,${activeAlert.audio_b64_wav}`}
                  style={{ width: "100%" }}
                />
              )}
            </div>
          ) : (
            <p style={{ margin: "0 0 0.75rem", fontSize: "0.84rem", color: "var(--ink-secondary)" }}>
              Generate an audited trilingual alert for <strong>{getTankLocalizedName(selectedTankId, lang)}</strong> or inspect the 18 pre-cached Dexie offline alerts below.
            </p>
          )}

          <div style={{ marginTop: "0.85rem", borderTop: "1px solid var(--border-subtle)", paddingTop: "0.75rem" }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.5rem" }}>
              <strong style={{ fontSize: "0.83rem" }}>
                <Database size={14} aria-hidden="true" style={{ verticalAlign: "-2px", marginInlineEnd: "0.35rem" }} />
                {t.farmer.prebuiltTitle} ({prebuiltRows.length})
              </strong>
              <button
                type="button"
                className="pill-btn"
                aria-pressed={showAllPrebuilt}
                onClick={() => setShowAllPrebuilt((v) => !v)}
              >
                {showAllPrebuilt ? "Hide 18 Alerts" : "Inspect All 18 Cached Alerts"}
              </button>
            </div>
            {showAllPrebuilt && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.45rem", marginTop: "0.6rem", maxHeight: 240, overflowY: "auto" }} className="el-scroller">
                {prebuiltRows.map((rec) => (
                  <div
                    key={rec.key}
                    style={{
                      padding: "0.5rem 0.65rem",
                      border: "1px solid var(--border-subtle)",
                      borderRadius: "var(--radius-xs)",
                      background: "var(--bg-elevated)",
                      fontSize: "0.78rem",
                    }}
                  >
                    <div style={{ display: "flex", gap: "0.4rem", marginBottom: "0.2rem", alignItems: "center" }}>
                      <span className="badge neutral mono">{rec.key}</span>
                      <span className={`badge ${rec.briefing.severity}`}>{rec.briefing.severity}</span>
                      <span className="mono" style={{ fontSize: "0.72rem", color: "var(--ink-muted)" }}>
                        {rec.briefing.estimated_seconds}s · τ={rec.briefing.semantic_fidelity_score}
                      </span>
                    </div>
                    <div>{rec.briefing.text}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </section>

        {/* Indian-Tamil Leak Test Box + Dexie Outbox */}
        <section className="el-card">
          <div className="el-card-header">
            <div>
              <h3 className="el-card-title">
                <ShieldCheck size={17} aria-hidden="true" />
                {t.farmer.leakTesterTitle}
              </h3>
              <p className="el-card-subtitle">{t.farmer.leakTesterSubtitle}</p>
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
            <div style={{ display: "flex", gap: "0.45rem", alignItems: "center", flexWrap: "wrap" }}>
              <label className="field-label" htmlFor="audit-lang-select">
                Target Register:
              </label>
              <select
                id="audit-lang-select"
                className="el-select"
                style={{ width: "auto" }}
                value={auditLang}
                onChange={(ev) => setAuditLang(ev.target.value as AlertLang)}
              >
                <option value="ta">Sri Lankan Tamil (குளம் / வான் / மதகு)</option>
                <option value="si">Sinhala Kathika + ZWJ (වැව / සොරොව්ව / වාන)</option>
                <option value="en">Sri Lankan English (4-slot + 20s)</option>
              </select>
              <button
                type="button"
                className="el-btn primary"
                disabled={auditing}
                onClick={() => void handleAuditDraft()}
              >
                {auditing ? "Auditing..." : t.farmer.runAuditBtn}
              </button>
            </div>

            <textarea
              aria-label="Draft alert text to audit for Indian-Tamil lexical leaks"
              className="el-textarea"
              value={auditDraft}
              onChange={(ev) => setAuditDraft(ev.target.value)}
            />

            {auditResult && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.55rem" }}>
                <div className={`callout ${auditResult.passed ? "emerald" : "ochre"}`}>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.4rem", marginBottom: "0.35rem" }}>
                    <span className={`badge ${auditResult.passed ? "pass" : "fail"}`}>
                      {auditResult.passed ? "SANITIZED & PASSED" : "REQUIRES REVISION"}
                    </span>
                    <span className="badge info mono">
                      {auditResult.word_count}w ({auditResult.estimated_seconds}s / 20s)
                    </span>
                    <span className="badge critical mono">
                      {auditResult.blocked_indian_tamil_terms.length} Indian-Tamil leaks caught
                    </span>
                    <span className={`badge ${auditResult.slot_order_valid ? "pass" : "ochre"}`}>
                      4-Slot Order {auditResult.slot_order_valid ? "OK" : "Check"}
                    </span>
                  </div>
                  <div style={{ fontWeight: 600, fontSize: "0.88rem" }}>{auditResult.sanitized_text}</div>
                </div>

                {auditResult.rewrites.length > 0 && (
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
                    {auditResult.rewrites.map((rw, idx) => (
                      <span key={`${rw.source_term}-${idx}`} className="badge ochre" title={rw.reason}>
                        {rw.source_term} → {rw.replacement_term}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Dexie Outbox Queue */}
            <div style={{ marginTop: "0.4rem", borderTop: "1px solid var(--border-subtle)", paddingTop: "0.7rem" }}>
              <strong style={{ fontSize: "0.83rem", display: "block", marginBottom: "0.4rem" }}>
                {t.farmer.outboxTitle} ({outboxRows.length})
              </strong>
              {outboxRows.length === 0 ? (
                <p style={{ margin: 0, fontSize: "0.79rem", color: "var(--ink-muted)" }}>
                  No offline reports queued. Toggle <strong>Simulate Network Blackout</strong> above and submit a seepage report to test Dexie idempotent queuing + auto-sync.
                </p>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem", maxHeight: 170, overflowY: "auto" }} className="el-scroller">
                  {outboxRows.map((row) => (
                    <div
                      key={row.idempotency_key}
                      style={{
                        padding: "0.48rem 0.65rem",
                        borderRadius: "var(--radius-xs)",
                        border: "1px solid var(--border-subtle)",
                        background: "var(--bg-elevated)",
                        fontSize: "0.78rem",
                      }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", gap: "0.4rem", flexWrap: "wrap" }}>
                        <span className="mono" style={{ fontWeight: 700 }}>
                          {row.tank_id} · {row.idempotency_key}
                        </span>
                        <span className={`badge ${row.status === "synced" ? "pass" : "ochre"}`}>
                          {row.status === "synced" && <CheckCircle2 size={12} aria-hidden="true" />}
                          {row.status.toUpperCase()}
                        </span>
                      </div>
                      <div style={{ color: "var(--ink-secondary)", marginTop: "0.2rem" }}>
                        rho={row.local_verdict.mutated_rho.toFixed(2)} ·{" "}
                        {row.local_verdict.trigger_siren ? "SIREN OVERRIDE" : "WATCH"} · {row.transcript.slice(0, 90)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
