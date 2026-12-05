import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Megaphone, Volume2 } from "lucide-react";
import { postJson } from "../../lib/api";
import { useT } from "../../lib/i18n";
import { useUi } from "../../lib/store";
import type { Lang } from "../../lib/types";

interface AlertResponse {
  text: string;
  lang: Lang;
  model: string | null;
  lexical_audit_passed: boolean;
  rewrites: string[];
  audio_url: string | null;
}

let lastAutoNonce = 0;

/** Drafts a short village warning with Gemini, checks Sri Lankan Tamil wording, and voices it with Gemini TTS. */
export function AlertComposer({ tankId }: { tankId: string }) {
  const t = useT();
  const { scenarioKey, timeIndex, lang: uiLang } = useUi();
  const alertAuto = useUi((s) => s.alertAuto);
  const [lang, setLang] = useState<Lang>(uiLang === "en" ? "si" : uiLang);
  const autoplay = useRef(false);
  const alert = useMutation({
    mutationFn: (l: Lang) => postJson<AlertResponse>("/api/alerts", { tank_id: tankId, scenario: scenarioKey, time_index: timeIndex, lang: l }),
    onSuccess: (data) => {
      if (autoplay.current && data.audio_url) void new Audio(data.audio_url).play().catch(() => undefined);
      autoplay.current = false;
    },
  });

  // The guided tour can ask for a warning in a given language (and plays it when it arrives).
  useEffect(() => {
    if (!alertAuto || alertAuto.tankId !== tankId || alertAuto.nonce <= lastAutoNonce) return;
    lastAutoNonce = alertAuto.nonce;
    useUi.setState({ alertAuto: null });
    setLang(alertAuto.lang);
    autoplay.current = true;
    alert.mutate(alertAuto.lang);
    // Fire once per request
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [alertAuto?.nonce]);

  return (
    <section>
      <h3 className="section-title">{t("tank.alert")}</h3>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
        <div className="segmented" role="group" aria-label={t("tank.alert.lang")}>
          {(["si", "ta", "en"] as Lang[]).map((l) => (
            <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)} lang={l}>
              {l === "si" ? "සිංහල" : l === "ta" ? "தமிழ்" : "English"}
            </button>
          ))}
        </div>
        <button type="button" className="btn btn-sm" onClick={() => alert.mutate(lang)} disabled={alert.isPending}>
          <Megaphone size={15} aria-hidden="true" />
          {alert.isPending ? t("common.loading") : t("tank.alert")}
        </button>
      </div>
      {alert.error && <p className="small" style={{ color: "var(--risk-3)" }}>{t("common.error", { message: alert.error.message })}</p>}
      {alert.data && (
        <div className="callout" style={{ marginTop: 10 }} lang={alert.data.lang}>
          <p style={{ margin: 0 }}>{alert.data.text}</p>
          <div className="xs muted" style={{ marginTop: 6, display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            {alert.data.model && <span>{alert.data.model}</span>}
            {alert.data.lang === "ta" && <span>{alert.data.lexical_audit_passed ? "✓ Sri Lankan Tamil wording" : "Tamil wording corrected"}</span>}
            {alert.data.audio_url && (
              <button type="button" className="btn btn-sm" onClick={() => void new Audio(alert.data!.audio_url!).play()}>
                <Volume2 size={14} aria-hidden="true" /> {t("tank.alert.listen")}
              </button>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
