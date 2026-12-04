import { useCallback, useEffect, useRef, useState } from "react";
import { Award, Compass, Radio, ShieldAlert, X } from "lucide-react";
import { ellangaApi, subscribeCascadeStream } from "./lib/api";
import { getStrings } from "./lib/i18n";
import {
  countPendingOutbox,
  ensurePrebuiltAlertsSeeded,
  flushOfflineOutbox,
  loadCachedSnapshot,
  saveCachedSnapshot,
  syncPrebuiltAlertsFromServer,
} from "./lib/offline";
import type { AlertLang, CascadeSnapshot, TankId } from "./lib/types";
import { EvalsFace } from "./components/EvalsFace";
import { FarmerFace } from "./components/FarmerFace";
import { ResilienceFace } from "./components/ResilienceFace";
import { TopBar } from "./components/TopBar";
import { CommandFace } from "./spatial/CommandFace";

const WORKSPACE_ID = "thirappane-default";

type FaceId = "command" | "farmer" | "resilience" | "evals";

const FACE_ORDER: FaceId[] = ["command", "farmer", "resilience", "evals"];

export function App() {
  const [snapshot, setSnapshot] = useState<CascadeSnapshot | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [activeFace, setActiveFace] = useState<FaceId>("command");
  const [lang, setLang] = useState<AlertLang>("en");
  const [selectedTankId, setSelectedTankId] = useState<TankId>("meegassegama");

  const [sseConnected, setSseConnected] = useState<boolean>(false);
  const [browserOnline, setBrowserOnline] = useState<boolean>(() =>
    typeof navigator !== "undefined" ? navigator.onLine : true
  );
  const [offlineSimulated, setOfflineSimulated] = useState<boolean>(false);
  const [pendingOutboxCount, setPendingOutboxCount] = useState<number>(0);
  const [busy, setBusy] = useState<boolean>(false);
  const [toastMsg, setToastMsg] = useState<string | null>(null);

  const tablistRef = useRef<HTMLDivElement>(null);
  const tabRefs = useRef<Record<FaceId, HTMLButtonElement | null>>({
    command: null,
    farmer: null,
    resilience: null,
    evals: null,
  });

  const t = getStrings(lang);
  const effectivelyOffline = offlineSimulated || !browserOnline;

  const notify = useCallback((msg: string) => {
    setToastMsg(msg);
  }, []);

  useEffect(() => {
    if (!toastMsg) return;
    const timer = window.setTimeout(() => setToastMsg(null), 5500);
    return () => window.clearTimeout(timer);
  }, [toastMsg]);

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const refreshOutboxCount = useCallback(async () => {
    const count = await countPendingOutbox();
    setPendingOutboxCount(count);
  }, []);

  const applySnapshot = useCallback((snap: CascadeSnapshot) => {
    setSnapshot(snap);
    setOfflineSimulated(Boolean(snap.offline_mode_simulated));
    void saveCachedSnapshot(snap);
  }, []);

  const runOutboxFlush = useCallback(async () => {
    const pending = await countPendingOutbox();
    if (pending === 0) return;
    const res = await flushOfflineOutbox((payload) => ellangaApi.submitSeepageReport(payload));
    await refreshOutboxCount();
    if (res.latestSnapshot) {
      applySnapshot(res.latestSnapshot);
    }
    if (res.syncedCount > 0) {
      notify(
        `Auto-synced ${res.syncedCount} offline Dexie seepage report(s) into live CP-SAT cascade.`
      );
    }
  }, [applySnapshot, notify, refreshOutboxCount]);

  // Initial hydration: seed 18 prebuilt offline alerts, read Dexie cache, then fetch live API
  useEffect(() => {
    let active = true;

    async function bootstrap() {
      await ensurePrebuiltAlertsSeeded();
      await refreshOutboxCount();

      const cached = await loadCachedSnapshot(WORKSPACE_ID);
      if (active && cached?.snapshot) {
        setSnapshot(cached.snapshot);
        setLoading(false);
      }

      try {
        const liveSnap = await ellangaApi.getSnapshot(WORKSPACE_ID);
        if (!active) return;
        applySnapshot(liveSnap);
        setLoadError(null);
        setLoading(false);

        // Hydrate server prebuilt alerts into Dexie in background
        ellangaApi
          .getPrebuiltAlerts()
          .then((res) => syncPrebuiltAlertsFromServer(res.alerts as Record<string, unknown>))
          .catch(() => undefined);
      } catch (err) {
        if (!active) return;
        if (!cached?.snapshot) {
          setLoadError(err instanceof Error ? err.message : String(err));
        }
        setLoading(false);
      }
    }

    void bootstrap();
    return () => {
      active = false;
    };
  }, [applySnapshot, refreshOutboxCount]);

  // Live SSE subscription (paused while simulated network blackout is active)
  useEffect(() => {
    if (effectivelyOffline) {
      setSseConnected(false);
      return;
    }
    const unsub = subscribeCascadeStream(
      WORKSPACE_ID,
      (snap) => {
        setSnapshot(snap);
        void saveCachedSnapshot(snap);
      },
      (connected) => setSseConnected(connected)
    );
    return () => unsub();
  }, [effectivelyOffline]);

  // Track browser online/offline events & auto-flush Dexie outbox on recovery
  useEffect(() => {
    const onOnline = () => {
      setBrowserOnline(true);
      if (!offlineSimulated) {
        void runOutboxFlush();
      }
    };
    const onOffline = () => {
      setBrowserOnline(false);
      setSseConnected(false);
    };
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [offlineSimulated, runOutboxFlush]);

  // Sync focusgroupstart attribute and scroll active tab into view (modern-web-guidance/tabs)
  useEffect(() => {
    for (const fid of FACE_ORDER) {
      const btn = tabRefs.current[fid];
      if (!btn) continue;
      if (fid === activeFace) {
        btn.setAttribute("focusgroupstart", "");
      } else {
        btn.removeAttribute("focusgroupstart");
      }
    }
    const activeBtn = tabRefs.current[activeFace];
    if (activeBtn && typeof activeBtn.scrollIntoView === "function") {
      activeBtn.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
  }, [activeFace]);

  // Roving tabindex fallback for tablist ONLY when native focusgroup is unsupported
  const handleTabKeyDown = (ev: React.KeyboardEvent<HTMLDivElement>) => {
    if ("focusGroup" in HTMLElement.prototype) return;
    const focusedIdx = FACE_ORDER.findIndex((fid) => tabRefs.current[fid] === document.activeElement);
    if (focusedIdx === -1) return;

    let nextIdx: number | null = null;
    if (ev.key === "ArrowRight") nextIdx = (focusedIdx + 1) % FACE_ORDER.length;
    else if (ev.key === "ArrowLeft") nextIdx = (focusedIdx - 1 + FACE_ORDER.length) % FACE_ORDER.length;
    else if (ev.key === "Home") nextIdx = 0;
    else if (ev.key === "End") nextIdx = FACE_ORDER.length - 1;

    if (nextIdx !== null) {
      ev.preventDefault();
      tabRefs.current[FACE_ORDER[nextIdx]]?.focus();
    }
  };

  // TopBar & CommandFace shared async actions
  const handleSelectScenario = async (scenarioKey: string) => {
    setBusy(true);
    try {
      const snap = await ellangaApi.loadScenario(scenarioKey, WORKSPACE_ID);
      applySnapshot(snap);
      notify(`Loaded scenario: ${scenarioKey}`);
    } catch (err) {
      notify(`Scenario error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const handleStepClock = async (hours: number) => {
    setBusy(true);
    try {
      const snap = await ellangaApi.stepClock(hours, WORKSPACE_ID);
      applySnapshot(snap);
      notify(`Advanced IWMI RR-48 cascade hydrology ODE by +${hours}h.`);
    } catch (err) {
      notify(`Clock step error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const handleRunNegotiation = async () => {
    if (effectivelyOffline) {
      notify("Offline mode active: live A2A/CP-SAT negotiation resumes once backhaul returns.");
      return;
    }
    setBusy(true);
    try {
      const snap = await ellangaApi.runNegotiation(2, WORKSPACE_ID);
      applySnapshot(snap);
      notify(
        `A2A negotiation (${snap.negotiation_rounds.length} rounds) + OR-Tools CP-SAT (${snap.optimization?.solver_status ?? "OK"}) complete — locked for HITL approval.`
      );
    } catch (err) {
      notify(`Negotiation error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const handleApproveHitl = async (approvedBy: string) => {
    if (effectivelyOffline) {
      notify("Cannot transmit HITL cloud signature while network blackout is active.");
      return;
    }
    const actor = approvedBy.trim() || "Eng. K. Perera (DAD Anuradhapura)";
    setBusy(true);
    try {
      const snap = await ellangaApi.approveHitl(actor, WORKSPACE_ID);
      applySnapshot(snap);
      notify(`HITL plan APPROVED by ${actor} — sorowwa notches applied to digital twin.`);
    } catch (err) {
      notify(`HITL approval error: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const handleToggleOffline = async (nextOffline: boolean) => {
    setBusy(true);
    try {
      setOfflineSimulated(nextOffline);
      if (browserOnline) {
        const res = await ellangaApi.toggleOffline(nextOffline, WORKSPACE_ID);
        setSnapshot(res.snapshot);
        void saveCachedSnapshot(res.snapshot);
        if (nextOffline && res.offline_gateway) {
          const gw = res.offline_gateway;
          notify(
            `Network blackout simulated — local village gateway evaluated ${String(gw.tank_id)} (${String(gw.delivery_status)})`
          );
        } else if (!nextOffline) {
          await runOutboxFlush();
          notify("Network restored — SSE reconnected & Dexie offline outbox checked.");
        }
      } else if (!nextOffline) {
        notify("Simulated blackout cleared, waiting for browser network connection.");
      }
    } catch {
      if (nextOffline) {
        notify("Offline blackout active — serving Dexie IndexedDB cache.");
      } else {
        void runOutboxFlush();
      }
    } finally {
      setBusy(false);
    }
  };

  const faceTabs: Array<{ id: FaceId; label: string; badge: string; icon: typeof Compass }> = [
    {
      id: "command",
      label: t.tabs.command,
      badge: "2D/3D · CP-SAT",
      icon: Compass,
    },
    {
      id: "farmer",
      label: t.tabs.farmer,
      badge: pendingOutboxCount > 0 ? `${pendingOutboxCount} queued` : "Voice · Dexie",
      icon: Radio,
    },
    {
      id: "resilience",
      label: t.tabs.resilience,
      badge: `${snapshot?.failure_mode_events.length ?? 0} guards`,
      icon: ShieldAlert,
    },
    {
      id: "evals",
      label: t.tabs.evals,
      badge: "45× · GIAHS",
      icon: Award,
    },
  ];

  const hasNativeFocusgroup =
    typeof HTMLElement !== "undefined" && "focusGroup" in HTMLElement.prototype;

  return (
    <div className="app-shell">
      <TopBar
        snapshot={snapshot}
        lang={lang}
        sseConnected={sseConnected}
        offlineSimulated={offlineSimulated}
        browserOnline={browserOnline}
        pendingOutboxCount={pendingOutboxCount}
        busy={busy}
        onSelectScenario={(key) => void handleSelectScenario(key)}
        onStepClock={(hrs) => void handleStepClock(hrs)}
        onChangeLang={setLang}
        onToggleOffline={(off) => void handleToggleOffline(off)}
      />

      {/* 4-Face Accessible ARIA Tablist */}
      <nav className="faces-nav-bar" aria-label="Ellanga Observatory Faces">
        <div
          ref={tablistRef}
          role="tablist"
          aria-label="Ellanga Four Faces"
          className="faces-tablist"
          onKeyDown={handleTabKeyDown}
          {...({ focusgroup: "tablist nomemory" } as Record<string, string>)}
        >
          {faceTabs.map((face) => {
            const Icon = face.icon;
            const selected = activeFace === face.id;
            return (
              <button
                key={face.id}
                ref={(el) => {
                  tabRefs.current[face.id] = el;
                }}
                type="button"
                role="tab"
                id={`tab-${face.id}`}
                aria-selected={selected}
                tabIndex={hasNativeFocusgroup ? undefined : selected ? 0 : -1}
                className="face-tab"
                onClick={() => setActiveFace(face.id)}
              >
                <Icon size={16} aria-hidden="true" />
                <span>{face.label}</span>
                <span className="face-tab-badge">{face.badge}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* Main Content Workspace */}
      <main className="app-main">
        {loading && !snapshot ? (
          <div className="face-panel-inner">
            <div className="el-card">
              <h2 className="el-card-title">Initializing Thirappane 6-Tank Digital Twin…</h2>
              <p className="el-card-subtitle">
                Connecting to IWMI RR-48 hydrology ODE, Sentinel-1C/1D SAR observations, and Dexie 4 offline store.
              </p>
            </div>
          </div>
        ) : !snapshot ? (
          <div className="face-panel-inner">
            <div className="el-card callout critical" role="alert">
              <h2 className="el-card-title">Backend Unreachable &amp; No Cached Snapshot Yet</h2>
              <p style={{ margin: "0.4rem 0 0" }}>
                Start the Ellanga FastAPI backend (<code className="mono">uvicorn ellanga_api.main:app --port 8000</code>) and reload.
                {loadError ? ` (${loadError})` : ""}
              </p>
            </div>
          </div>
        ) : (
          <>
            <div
              role="tabpanel"
              aria-labelledby="tab-command"
              hidden={activeFace !== "command"}
            >
              {activeFace === "command" && (
                <div className="face-panel-inner">
                  <CommandFace
                    snapshot={snapshot}
                    lang={lang}
                    selectedTankId={selectedTankId}
                    onSelectTank={setSelectedTankId}
                    onRunNegotiation={handleRunNegotiation}
                    onApproveHitl={handleApproveHitl}
                    onStepClock={handleStepClock}
                    busy={busy}
                  />
                </div>
              )}
            </div>

            <div
              role="tabpanel"
              aria-labelledby="tab-farmer"
              hidden={activeFace !== "farmer"}
            >
              {activeFace === "farmer" && (
                <FarmerFace
                  snapshot={snapshot}
                  lang={lang}
                  selectedTankId={selectedTankId}
                  offlineActive={effectivelyOffline}
                  onSelectTank={setSelectedTankId}
                  onSnapshotUpdate={applySnapshot}
                  onOutboxChanged={() => void refreshOutboxCount()}
                  onNotify={notify}
                />
              )}
            </div>

            <div
              role="tabpanel"
              aria-labelledby="tab-resilience"
              hidden={activeFace !== "resilience"}
            >
              {activeFace === "resilience" && (
                <ResilienceFace
                  snapshot={snapshot}
                  lang={lang}
                  selectedTankId={selectedTankId}
                  offlineActive={effectivelyOffline}
                  onSnapshotUpdate={applySnapshot}
                  onNotify={notify}
                />
              )}
            </div>

            <div
              role="tabpanel"
              aria-labelledby="tab-evals"
              hidden={activeFace !== "evals"}
            >
              {activeFace === "evals" && (
                <EvalsFace
                  snapshot={snapshot}
                  lang={lang}
                  offlineActive={effectivelyOffline}
                />
              )}
            </div>
          </>
        )}
      </main>

      <footer className="app-footer">
        <div className="app-footer-inner">
          <span>
            Ellanga · IWMI RR-48 Thirappane 6-Tank Cascade (Anuradhapura, Sri Lanka) · Ponrajah (1984) Hydraulics · FAO-GIAHS
          </span>
          <span className="mono">
            Workspace: {snapshot?.workspace_id ?? WORKSPACE_ID} · Dexie 4 Offline-First · 100% Deterministic
          </span>
        </div>
      </footer>

      {toastMsg && (
        <div className="status-toast" role="status" aria-live="polite">
          <span style={{ flex: 1 }}>{toastMsg}</span>
          <button
            type="button"
            aria-label="Dismiss status notification"
            onClick={() => setToastMsg(null)}
            style={{
              background: "transparent",
              border: 0,
              color: "inherit",
              cursor: "pointer",
              padding: "0.15rem",
              display: "grid",
              placeItems: "center",
            }}
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  );
}

export default App;
