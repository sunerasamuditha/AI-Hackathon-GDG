import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Clock,
  CloudRain,
  Database,
  Droplets,
  Moon,
  Sun,
  Waves,
  Wifi,
  WifiOff,
} from "lucide-react";
import { getStrings } from "../lib/i18n";
import type { AlertLang, CascadeSnapshot } from "../lib/types";

export interface TopBarProps {
  snapshot: CascadeSnapshot | null;
  lang: AlertLang;
  sseConnected: boolean;
  offlineSimulated: boolean;
  browserOnline: boolean;
  pendingOutboxCount: number;
  busy: boolean;
  onSelectScenario: (scenarioKey: string) => void;
  onStepClock: (hours: number) => void;
  onChangeLang: (lang: AlertLang) => void;
  onToggleOffline: (offline: boolean) => void;
}

const COLOR_SCHEME_KEY = "color-scheme";

function applyMetaColorScheme(stored: string | null): void {
  let meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = "color-scheme";
    document.head.appendChild(meta);
  }
  meta.content = stored === "light" || stored === "dark" ? stored : "light dark";
}

function readStoredColorScheme(): "light" | "dark" | null {
  try {
    const val = window.localStorage.getItem(COLOR_SCHEME_KEY);
    return val === "light" || val === "dark" ? val : null;
  } catch {
    return null;
  }
}

function formatClockDisplay(iso: string | undefined): string {
  if (!iso) return "--";
  return iso.replace("T", " ").replace("+05:30", " IST").replace("Z", " UTC");
}

export function TopBar({
  snapshot,
  lang,
  sseConnected,
  offlineSimulated,
  browserOnline,
  pendingOutboxCount,
  busy,
  onSelectScenario,
  onStepClock,
  onChangeLang,
  onToggleOffline,
}: TopBarProps) {
  const t = getStrings(lang);
  const toolbarRef = useRef<HTMLDivElement>(null);
  const [storedScheme, setStoredScheme] = useState<"light" | "dark" | null>(() =>
    readStoredColorScheme()
  );
  const [toolbarAnnouncement, setToolbarAnnouncement] = useState<string>("");

  const effectivelyOffline = offlineSimulated || !browserOnline;

  // Keep <meta name="color-scheme"> synchronized on mount and across tabs
  useEffect(() => {
    applyMetaColorScheme(storedScheme);
  }, [storedScheme]);

  useEffect(() => {
    const onStorage = (ev: StorageEvent) => {
      if (ev.key === COLOR_SCHEME_KEY || ev.key === null) {
        const next = readStoredColorScheme();
        setStoredScheme(next);
        applyMetaColorScheme(next);
      }
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  // Roving tabindex fallback ONLY when native focusgroup is unsupported (modern-web-guidance/toolbar)
  useEffect(() => {
    const bar = toolbarRef.current;
    if (!bar || "focusGroup" in HTMLElement.prototype) return;

    const getItems = () =>
      Array.from(bar.querySelectorAll<HTMLButtonElement>('button[type="button"]'));

    const items = getItems();
    items.forEach((btn, idx) => {
      btn.tabIndex = idx === 0 ? 0 : -1;
    });

    const onFocusIn = (ev: FocusEvent) => {
      const target = ev.target as HTMLButtonElement | null;
      const current = getItems();
      if (target && current.includes(target)) {
        current.forEach((b) => {
          b.tabIndex = b === target ? 0 : -1;
        });
      }
    };

    const onKeyDown = (ev: KeyboardEvent) => {
      const current = getItems();
      const idx = current.indexOf(document.activeElement as HTMLButtonElement);
      if (idx === -1) return;

      const rtl = getComputedStyle(bar).direction === "rtl";
      let nextIdx: number | null = null;
      if (ev.key === "ArrowRight") nextIdx = (idx + (rtl ? -1 : 1) + current.length) % current.length;
      else if (ev.key === "ArrowLeft") nextIdx = (idx + (rtl ? 1 : -1) + current.length) % current.length;
      else if (ev.key === "Home") nextIdx = 0;
      else if (ev.key === "End") nextIdx = current.length - 1;

      if (nextIdx !== null) {
        ev.preventDefault();
        current.forEach((b, i) => {
          b.tabIndex = i === nextIdx ? 0 : -1;
        });
        current[nextIdx].focus();
      }
    };

    bar.addEventListener("focusin", onFocusIn);
    bar.addEventListener("keydown", onKeyDown);
    return () => {
      bar.removeEventListener("focusin", onFocusIn);
      bar.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  const handleToggleTheme = () => {
    const systemPrefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    const systemScheme: "light" | "dark" = systemPrefersDark ? "dark" : "light";
    const currentlyRendered: "light" | "dark" = storedScheme ?? systemScheme;
    const target: "light" | "dark" = currentlyRendered === "dark" ? "light" : "dark";

    const nextStored: "light" | "dark" | null = target === systemScheme ? null : target;
    try {
      if (nextStored === null) {
        window.localStorage.removeItem(COLOR_SCHEME_KEY);
      } else {
        window.localStorage.setItem(COLOR_SCHEME_KEY, nextStored);
      }
    } catch {
      // Apply theme in memory even if localStorage is blocked
    }
    setStoredScheme(nextStored);
    applyMetaColorScheme(nextStored);
    setToolbarAnnouncement(target === "dark" ? "Switched to dark theme" : "Switched to light theme");
  };

  const activeScenario = snapshot?.scenario_name ?? "cyclone_ditwah_72h";
  const activeRegime = snapshot?.regime ?? "maha_cyclone";

  const triggerScenario = (key: string, label: string) => {
    if (busy) return;
    setToolbarAnnouncement(`Loading scenario ${label}`);
    onSelectScenario(key);
  };

  const triggerStep = (hours: number) => {
    if (busy) return;
    setToolbarAnnouncement(`Advancing virtual clock by +${hours} hours`);
    onStepClock(hours);
  };

  return (
    <header className="topbar-wrap">
      <div className="topbar-brand-row">
        <div className="brand-lockup">
          <div className="brand-crest" aria-hidden="true">
            <Waves size={19} strokeWidth={2.2} />
          </div>
          <div>
            <h1 className="brand-title">{t.brandTitle}</h1>
            <p className="brand-subtitle">{t.brandSubtitle}</p>
          </div>
        </div>

        <div className="topbar-telemetry-cluster">
          <span
            className={`hud-pill ${
              effectivelyOffline ? "offline" : sseConnected ? "live" : ""
            }`}
          >
            <span className="hud-dot" aria-hidden="true" />
            {effectivelyOffline ? (
              <>
                <WifiOff size={13} aria-hidden="true" />
                {t.offlineCache}
              </>
            ) : sseConnected ? (
              <>
                <Wifi size={13} aria-hidden="true" />
                {t.liveSse}
              </>
            ) : (
              t.reconnecting
            )}
          </span>

          <span className={`hud-pill regime-${activeRegime}`}>
            {t.regimes[activeRegime]}
          </span>

          <span className="hud-pill mono" title="Virtual Hydrological Clock">
            <Clock size={13} aria-hidden="true" />
            {formatClockDisplay(snapshot?.virtual_clock_iso)}
          </span>

          {pendingOutboxCount > 0 && (
            <span className="hud-pill offline mono">
              <Database size={13} aria-hidden="true" />
              {pendingOutboxCount} {t.outboxQueued}
            </span>
          )}
        </div>
      </div>

      {/* Zero-Login Judge Sandbox Bar */}
      <div className="sandbox-bar-wrap">
        <div
          ref={toolbarRef}
          role="toolbar"
          aria-label="Ellanga Zero-Login Judge Sandbox Controls"
          className="sandbox-toolbar"
          {...({ focusgroup: "toolbar wrap" } as Record<string, string>)}
        >
          <div role="group" aria-label={t.sandboxLabel} className="toolbar-group">
            <span className="toolbar-label">{t.sandboxLabel}</span>
            <button
              type="button"
              className="tb-btn"
              aria-pressed={activeScenario === "cyclone_ditwah_72h"}
              aria-disabled={busy || effectivelyOffline}
              onClick={() =>
                !effectivelyOffline &&
                triggerScenario("cyclone_ditwah_72h", t.scenarios.cyclone_ditwah_72h)
              }
            >
              <CloudRain size={14} aria-hidden="true" />
              {t.scenarios.cyclone_ditwah_72h}
            </button>
            <button
              type="button"
              className="tb-btn"
              aria-pressed={activeScenario === "aluth_divulwewa_seepage"}
              aria-disabled={busy || effectivelyOffline}
              onClick={() =>
                !effectivelyOffline &&
                triggerScenario("aluth_divulwewa_seepage", t.scenarios.aluth_divulwewa_seepage)
              }
            >
              <AlertTriangle size={14} aria-hidden="true" />
              {t.scenarios.aluth_divulwewa_seepage}
            </button>
            <button
              type="button"
              className="tb-btn"
              aria-pressed={activeScenario === "yala_2026_drought"}
              aria-disabled={busy || effectivelyOffline}
              onClick={() =>
                !effectivelyOffline &&
                triggerScenario("yala_2026_drought", t.scenarios.yala_2026_drought)
              }
            >
              <Droplets size={14} aria-hidden="true" />
              {t.scenarios.yala_2026_drought}
            </button>
          </div>

          <span role="separator" aria-orientation="vertical" className="toolbar-sep" />

          <div role="group" aria-label={t.clockLabel} className="toolbar-group">
            <span className="toolbar-label">{t.clockLabel}</span>
            <button
              type="button"
              className="tb-btn mono"
              aria-disabled={busy || effectivelyOffline}
              onClick={() => !effectivelyOffline && triggerStep(6)}
            >
              +6h
            </button>
            <button
              type="button"
              className="tb-btn mono"
              aria-disabled={busy || effectivelyOffline}
              onClick={() => !effectivelyOffline && triggerStep(12)}
            >
              +12h
            </button>
          </div>

          <span role="separator" aria-orientation="vertical" className="toolbar-sep" />

          <div role="group" aria-label={t.langLabel} className="toolbar-group">
            <button
              type="button"
              className="tb-btn"
              aria-pressed={lang === "en"}
              onClick={() => {
                onChangeLang("en");
                setToolbarAnnouncement("Language set to English");
              }}
            >
              EN
            </button>
            <button
              type="button"
              className="tb-btn"
              aria-pressed={lang === "si"}
              onClick={() => {
                onChangeLang("si");
                setToolbarAnnouncement("භාෂාව සිංහල ලෙස සකසන ලදී");
              }}
            >
              සිංහල
            </button>
            <button
              type="button"
              className="tb-btn"
              aria-pressed={lang === "ta"}
              onClick={() => {
                onChangeLang("ta");
                setToolbarAnnouncement("மொழி தமிழ் என அமைக்கப்பட்டது");
              }}
            >
              தமிழ்
            </button>
          </div>

          <span role="separator" aria-orientation="vertical" className="toolbar-sep" />

          <div role="group" aria-label="Theme and network resilience" className="toolbar-group">
            <button
              type="button"
              className="tb-btn"
              onClick={handleToggleTheme}
              title="Toggle light/dark color scheme"
            >
              <span className="theme-branch-dark">
                <Moon size={14} aria-hidden="true" />
                <span>{t.themeToDark}</span>
              </span>
              <span className="theme-branch-light">
                <Sun size={14} aria-hidden="true" />
                <span>{t.themeToLight}</span>
              </span>
            </button>

            <button
              type="button"
              className="tb-btn danger-toggle"
              aria-pressed={offlineSimulated}
              aria-disabled={busy}
              onClick={() => {
                if (busy) return;
                const next = !offlineSimulated;
                setToolbarAnnouncement(
                  next ? "Simulated network blackout enabled" : "Network restored; syncing offline outbox"
                );
                onToggleOffline(next);
              }}
            >
              <WifiOff size={14} aria-hidden="true" />
              {offlineSimulated ? t.blackoutActiveBtn : t.blackoutBtn}
            </button>
          </div>
        </div>

        {/* Always-present status region outside the toolbar for screen-reader announcements */}
        <p role="status" className="sr-only">
          {toolbarAnnouncement}
        </p>
      </div>

      {effectivelyOffline && (
        <div className="blackout-banner" role="alert">
          <div className="blackout-banner-inner">
            <span>{t.blackoutBannerTitle}</span>
            <span style={{ fontWeight: 500 }}>{t.blackoutBannerDetail}</span>
          </div>
        </div>
      )}
    </header>
  );
}
