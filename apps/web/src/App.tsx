import { lazy, Suspense, useEffect } from "react";
import { Route, Switch } from "wouter";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { TopBar } from "./components/TopBar";
import { MapPage } from "./features/map/MapPage";
import { useUi } from "./lib/store";
import { useT } from "./lib/i18n";

const PlanPage = lazy(() => import("./features/plan/PlanPage"));
const FieldApp = lazy(() => import("./features/field/FieldApp"));
const LabPage = lazy(() => import("./features/lab/LabPage"));
const CopilotPanel = lazy(() => import("./features/copilot/CopilotPanel"));
const Tour = lazy(() => import("./features/tour/Tour"));

function useThemeAttribute() {
  const theme = useUi((s) => s.theme);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const apply = () => {
      const dark = theme === "dark" || (theme === "system" && media.matches);
      document.documentElement.dataset.theme = dark ? "dark" : "light";
    };
    apply();
    media.addEventListener("change", apply);
    return () => media.removeEventListener("change", apply);
  }, [theme]);
}

export function App() {
  useThemeAttribute();
  const lang = useUi((s) => s.lang);
  const copilotOpen = useUi((s) => s.copilotOpen);
  const touring = useUi((s) => s.tourStep !== null);
  const t = useT();
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  return (
    <div className="app">
      <TopBar />
      <ErrorBoundary
        fallback={(retry) => (
          <div className="page-inner">
            <p>{t("common.crashed")}</p>
            <button type="button" className="btn" onClick={retry}>
              {t("common.retry")}
            </button>
          </div>
        )}
      >
        <Suspense fallback={<div className="page-inner muted">{t("common.loading")}</div>}>
          <Switch>
            <Route path="/plan" component={PlanPage} />
            <Route path="/field" component={FieldApp} />
            <Route path="/lab" component={LabPage} />
            <Route component={MapPage} />
          </Switch>
        </Suspense>
      </ErrorBoundary>
      {/* Their own boundaries: loading the assistant or the tour must never hide the page underneath */}
      <Suspense fallback={null}>{copilotOpen && <CopilotPanel />}</Suspense>
      <Suspense fallback={null}>{touring && <Tour />}</Suspense>
    </div>
  );
}
