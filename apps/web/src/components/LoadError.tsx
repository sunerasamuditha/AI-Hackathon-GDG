import { useUi } from "../lib/store";
import { useT } from "../lib/i18n";

/** A page that could not load its data: say why, offer to try again and, from Live mode, a way back to a replay. */
export function LoadError({ message, onRetry }: { message: string; onRetry: () => void }) {
  const t = useT();
  const { scenarioKey, setScenario } = useUi();
  return (
    <main className="page">
      <div className="page-inner">
        <div className="callout danger">{t("common.error", { message })}</div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
          <button type="button" className="btn" onClick={onRetry}>
            {t("common.retry")}
          </button>
          {scenarioKey !== "ditwah_2025" && (
            <button type="button" className="btn" onClick={() => setScenario("ditwah_2025")}>
              {t("scenario.openReplay")}
            </button>
          )}
        </div>
      </div>
    </main>
  );
}
