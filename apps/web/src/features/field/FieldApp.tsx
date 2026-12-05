import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Camera, CloudOff, Mic, MicOff, Phone, Send, ShieldAlert, X } from "lucide-react";
import { ApiError, getJson, postJson, useRegistry } from "../../lib/api";
import { fmtDateTime, fmtNumber, tankName } from "../../lib/format";
import { useT, type MessageKey } from "../../lib/i18n";
import { flushOutbox, onOutboxChange, pendingReports, queueReport, type QueuedReport } from "../../lib/outbox";
import { useUi } from "../../lib/store";
import type { Lang, TankStatic } from "../../lib/types";

interface Triage {
  source: "gemini-decisions-api" | "gemini-vertex" | "offline-rubric";
  model: string | null;
  calibrated: boolean;
  p_active_piping: number;
  p_muddy_seepage: number;
  p_sluice_undermining: number;
  p_overtopping: number;
  failure_mode: string;
  urgency_0_4: number;
  advice: string;
  tank_id: string;
  fill_pct: number;
}

interface FieldReport {
  at_utc: string;
  tank_id: string;
  text: string;
  source: string;
  failure_mode: string;
  urgency_0_4: number;
  has_photo?: boolean;
}

const SPEECH_LANG: Record<Lang, string> = { en: "en-LK", si: "si-LK", ta: "ta-LK" };

function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    return () => {
      window.removeEventListener("online", up);
      window.removeEventListener("offline", down);
    };
  }, []);
  return online;
}

/** Shrink a photo to at most 1280 px and JPEG, so it sends quickly on a rural connection. */
async function compressPhoto(file: File): Promise<string> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", 0.8);
}

type SpeechCtor = new () => {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
};

function speechCtor(): SpeechCtor | null {
  const w = window as unknown as { SpeechRecognition?: SpeechCtor; webkitSpeechRecognition?: SpeechCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

export default function FieldApp() {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const registry = useRegistry();
  const online = useOnline();
  const qc = useQueryClient();
  const [tank, setTank] = useState<TankStatic | null>(null);
  const [query, setQuery] = useState("");
  const [text, setText] = useState("");
  const [photo, setPhoto] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Triage | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<QueuedReport[]>([]);
  const [listening, setListening] = useState(false);
  const recRef = useRef<InstanceType<SpeechCtor> | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const reports = useQuery({ queryKey: ["reports"], queryFn: () => getJson<{ reports: FieldReport[] }>("/api/reports"), enabled: online, refetchInterval: 30_000 });
  const names = useMemo(() => new Map((registry.data?.tanks ?? []).map((x) => [x.id, x])), [registry.data]);

  const matches = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle || !registry.data) return [];
    return registry.data.tanks
      .filter((x) => [x.name_en, x.name_si, x.name_ta, x.nearest_place].some((s) => s?.toLowerCase().includes(needle)))
      .sort((a, b) => b.area_ha - a.area_ha)
      .slice(0, 6);
  }, [query, registry.data]);

  const refreshPending = useCallback(() => {
    void pendingReports().then(setPending);
  }, []);

  const send = useCallback(async (payload: Record<string, unknown>) => postJson<Triage>("/api/triage", payload), []);

  const flush = useCallback(() => {
    void flushOutbox(
      async (r) => {
        await send(r.payload);
      },
      (r) => {
        setNotice(t("field.sent.queued", { tank: r.tankLabel }));
        void qc.invalidateQueries({ queryKey: ["reports"] });
      },
    );
  }, [send, t, qc]);

  useEffect(() => {
    refreshPending();
    const off = onOutboxChange(refreshPending);
    return () => {
      off();
    };
  }, [refreshPending]);

  useEffect(() => {
    if (online) flush();
  }, [online, flush]);

  const onPhoto = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      setPhoto(await compressPhoto(file));
    } catch {
      setError(t("common.error", { message: "photo" }));
    }
  };

  const toggleSpeech = () => {
    const Ctor = speechCtor();
    if (!Ctor) return;
    if (listening) {
      recRef.current?.stop();
      return;
    }
    const rec = new Ctor();
    rec.lang = SPEECH_LANG[lang];
    rec.interimResults = false;
    rec.continuous = false;
    rec.onresult = (e) => {
      const said = Array.from(e.results)
        .map((r) => r[0].transcript)
        .join(" ");
      setText((prev) => (prev ? `${prev} ${said}` : said));
    };
    rec.onend = () => setListening(false);
    rec.onerror = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    if (!tank) {
      setError(t("field.choose"));
      return;
    }
    const payload: Record<string, unknown> = { tank_id: tank.id, text: text.trim(), lang, scenario: useUi.getState().scenarioKey, time_index: useUi.getState().timeIndex };
    if (photo) {
      payload.image_b64 = photo;
      payload.image_mime = "image/jpeg";
    }
    const label = tankName(tank, lang);
    if (!navigator.onLine) {
      await queueReport({ tankId: tank.id, tankLabel: label, payload });
      setNotice(t("field.queued"));
      return;
    }
    setBusy(true);
    try {
      setResult(await send(payload));
      void qc.invalidateQueries({ queryKey: ["reports"] });
    } catch (err) {
      if (err instanceof ApiError) setError(err.message);
      else {
        await queueReport({ tankId: tank.id, tankLabel: label, payload });
        setNotice(t("field.queued"));
      }
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setResult(null);
    setText("");
    setPhoto(null);
    setNotice(null);
  };

  return (
    <main className="field-page">
      <div className="field-inner">
        <header>
          <h1 className="page-title" style={{ fontSize: 24 }}>
            {t("field.title")}
          </h1>
          <p className="page-lede" style={{ fontSize: 15 }}>
            {t("field.intro")}
          </p>
        </header>

        <div className="banner danger-banner" role="note">
          <Phone size={16} aria-hidden="true" /> {t("field.call")}
        </div>
        {!online && (
          <div className="banner" role="status">
            <CloudOff size={16} aria-hidden="true" /> {t("field.offline")}
          </div>
        )}
        {pending.length > 0 && (
          <div className="banner" role="status">
            {t("field.pending", { n: pending.length })}
          </div>
        )}
        {notice && (
          <div className="callout" role="status">
            {notice}
          </div>
        )}

        {result ? (
          <TriageCard result={result} tank={names.get(result.tank_id) ?? null} onAgain={reset} />
        ) : (
          <form className="card field-form" onSubmit={submit}>
            <div>
              <span className="label" id="tank-label">
                {t("field.tank")}
              </span>
              {tank ? (
                <div className="chosen-tank">
                  <strong>{tankName(tank, lang)}</strong>
                  <span className="xs muted">{tank.nearest_place}</span>
                  <button type="button" className="btn btn-icon btn-ghost" aria-label={t("common.close")} onClick={() => setTank(null)}>
                    <X size={16} />
                  </button>
                </div>
              ) : (
                <>
                  <input className="input" aria-labelledby="tank-label" placeholder={t("field.tank.search")} value={query} onChange={(e) => setQuery(e.target.value)} />
                  {matches.length > 0 && (
                    <ul className="tank-list" style={{ marginTop: 6 }}>
                      {matches.map((m) => (
                        <li key={m.id}>
                          <button
                            type="button"
                            className="tank-row"
                            onClick={() => {
                              setTank(m);
                              setQuery("");
                            }}
                          >
                            <span className="dot" style={{ background: "var(--brand)" }} />
                            <span style={{ minWidth: 0 }}>
                              <span className="tank-row-name" style={{ display: "block" }}>
                                {tankName(m, lang)}
                              </span>
                              <span className="tank-row-meta">{m.nearest_place}</span>
                            </span>
                            <span className="tank-row-val muted">
                              {fmtNumber(m.area_ha, lang)} {t("common.ha")}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </>
              )}
            </div>

            <div>
              <label className="label" htmlFor="report-text">
                {t("field.what")}
              </label>
              <textarea id="report-text" className="textarea" placeholder={t("field.what.placeholder")} value={text} onChange={(e) => setText(e.target.value)} minLength={3} maxLength={2000} required />
              <div className="field-tools">
                {speechCtor() && (
                  <button type="button" className="btn btn-sm" aria-pressed={listening} onClick={toggleSpeech}>
                    {listening ? <MicOff size={15} aria-hidden="true" /> : <Mic size={15} aria-hidden="true" />}
                    {listening ? t("field.listening") : t("field.speak")}
                  </button>
                )}
                <span className="xs muted">{t("field.examples")}:</span>
                {(["field.example.1", "field.example.2", "field.example.3"] as MessageKey[]).map((k, i) => (
                  <button key={k} type="button" className="chip chip-btn" onClick={() => setText(t(k))}>
                    {i + 1}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <input ref={fileRef} type="file" accept="image/*" capture="environment" hidden onChange={onPhoto} />
              <button type="button" className="photo-drop" onClick={() => fileRef.current?.click()}>
                {photo ? <img src={photo} alt="" /> : <Camera size={26} aria-hidden="true" />}
                <span className="small">{photo ? t("field.photo.change") : t("field.photo")}</span>
              </button>
            </div>

            {error && (
              <p className="small" role="alert" style={{ color: "var(--risk-3)", margin: 0 }}>
                {error}
              </p>
            )}
            <button type="submit" className="btn btn-primary big-btn" disabled={busy || text.trim().length < 3}>
              <Send size={18} aria-hidden="true" /> {busy ? t("field.sending") : t("field.send")}
            </button>
          </form>
        )}

        {(reports.data?.reports.length ?? 0) > 0 && (
          <section className="card">
            <h2 className="section-title">{t("field.recent")}</h2>
            <ul className="report-list">
              {reports.data!.reports.slice(0, 8).map((r) => {
                const tk = names.get(r.tank_id);
                const u = Math.round(r.urgency_0_4);
                return (
                  <li key={`${r.at_utc}-${r.tank_id}`}>
                    <span className={`pill r${Math.min(3, u)}`}>{t(`field.urgency.${Math.min(4, u)}` as MessageKey)}</span>
                    <span className="small">
                      <strong>{tk ? tankName(tk, lang) : r.tank_id}</strong> · {r.text}
                    </span>
                    <span className="xs muted">{fmtDateTime(r.at_utc, lang)}</span>
                  </li>
                );
              })}
            </ul>
          </section>
        )}
      </div>
    </main>
  );
}

function TriageCard({ result, tank, onAgain }: { result: Triage; tank: TankStatic | null; onAgain: () => void }) {
  const t = useT();
  const lang = useUi((s) => s.lang);
  const u = Math.max(0, Math.min(4, Math.round(result.urgency_0_4)));
  const tone = Math.min(3, u);
  const probs: [MessageKey, number][] = [
    ["field.prob.piping", result.p_active_piping],
    ["field.prob.muddy", result.p_muddy_seepage],
    ["field.prob.sluice", result.p_sluice_undermining],
    ["field.prob.overtop", result.p_overtopping],
  ];
  return (
    <section className="card triage" aria-live="polite">
      <h2 className="section-title">{t("field.result")}</h2>
      <div className={`urgency u${tone}`}>
        <ShieldAlert size={22} aria-hidden="true" />
        <div>
          <div className="urgency-word">{t(`field.urgency.${u}` as MessageKey)}</div>
          <div className="small">
            {t("field.urgency")} {u} / 4 · {tank ? tankName(tank, lang) : result.tank_id}
          </div>
        </div>
      </div>
      <p className="advice">{result.advice}</p>
      <dl className="facts">
        <dt>{t("field.mode")}</dt>
        <dd>{t(`field.mode.${result.failure_mode}` as MessageKey)}</dd>
      </dl>
      <div className="bars">
        {probs.map(([k, p]) => (
          <div key={k} className="bar-row">
            <span className="bar-label">{t(k)}</span>
            <span className="bar-track">
              <span className="bar-fill" style={{ width: `${Math.round(p * 100)}%`, background: p >= 0.6 ? "var(--risk-3)" : p >= 0.3 ? "var(--risk-2)" : "var(--risk-0)" }} />
            </span>
            <span className="bar-value tabular">{Math.round(p * 100)}%</span>
          </div>
        ))}
      </div>
      <p className="xs muted" style={{ margin: 0 }}>
        {result.fill_pct >= 100 ? t("field.fill.spilling") : t("field.fill", { fill: fmtNumber(result.fill_pct, lang) })} ·{" "}
        {t("field.result.by", { model: t(`field.source.${result.source}` as MessageKey) })}
      </p>
      <button type="button" className="btn big-btn" onClick={onAgain}>
        {t("field.another")}
      </button>
    </section>
  );
}
