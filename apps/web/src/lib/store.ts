import { create } from "zustand";
import type { Lang, PlanMode } from "./types";

type Theme = "system" | "light" | "dark";
type MapType = "hybrid" | "satellite" | "terrain" | "roadmap";

/** A camera move for the 3D view (the tour and tank selection ask for these; `nonce` makes repeats fire). */
export interface FlyTarget {
  lat: number;
  lng: number;
  range: number;
  tilt?: number;
  heading?: number;
  orbit?: boolean;
  nonce: number;
}

export type DrawerTab = "now" | "plan" | "history" | "details";

interface UiState {
  lang: Lang;
  theme: Theme;
  scenarioKey: string;
  timeIndex: number;
  playing: boolean;
  mode: PlanMode;
  selectedTankId: string | null;
  mapType: MapType;
  showFlows: boolean;
  showRain: boolean;
  view3d: boolean;
  flyTo: FlyTarget | null;
  copilotOpen: boolean;
  copilotAsk: { text: string; nonce: number } | null;
  tourStep: number | null;
  tourAuto: boolean;
  planCascade: string | null;
  drawerTab: DrawerTab;
  alertAuto: { tankId: string; lang: Lang; nonce: number } | null;
  setLang: (lang: Lang) => void;
  setTheme: (theme: Theme) => void;
  setScenario: (key: string) => void;
  setTimeIndex: (i: number) => void;
  setPlaying: (p: boolean) => void;
  setMode: (m: PlanMode) => void;
  selectTank: (id: string | null) => void;
  setMapType: (t: MapType) => void;
  toggleFlows: () => void;
  toggleRain: () => void;
  setView3d: (on: boolean) => void;
  fly: (target: Omit<FlyTarget, "nonce">) => void;
  setCopilotOpen: (open: boolean) => void;
  askCopilot: (text: string) => void;
  setTourStep: (step: number | null) => void;
  setTourAuto: (on: boolean) => void;
  setPlanCascade: (id: string | null) => void;
  setDrawerTab: (tab: DrawerTab) => void;
  autoAlert: (tankId: string, lang: Lang) => void;
}

function readPref<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const v = window.localStorage.getItem(key);
    return v && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
  } catch {
    return fallback;
  }
}

function writePref(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    /* storage may be unavailable (private mode); preferences then last for the session */
  }
}

let nonce = 0;

export const useUi = create<UiState>((set) => ({
  lang: readPref<Lang>("ellanga.lang", ["en", "si", "ta"], "en"),
  theme: readPref<Theme>("ellanga.theme", ["system", "light", "dark"], "system"),
  scenarioKey: "ditwah_2025",
  timeIndex: 0,
  playing: false,
  mode: "plan",
  selectedTankId: null,
  mapType: "hybrid",
  showFlows: true,
  showRain: true,
  view3d: false,
  flyTo: null,
  copilotOpen: false,
  copilotAsk: null,
  tourStep: null,
  tourAuto: false,
  planCascade: null,
  drawerTab: "now",
  alertAuto: null,
  setLang: (lang) => {
    writePref("ellanga.lang", lang);
    document.documentElement.lang = lang;
    set({ lang });
  },
  setTheme: (theme) => {
    writePref("ellanga.theme", theme);
    set({ theme });
  },
  setScenario: (scenarioKey) => set({ scenarioKey, timeIndex: 0, playing: false }),
  setTimeIndex: (timeIndex) => set({ timeIndex }),
  setPlaying: (playing) => set({ playing }),
  setMode: (mode) => set({ mode }),
  selectTank: (selectedTankId) => set({ selectedTankId, drawerTab: "now" }),
  setMapType: (mapType) => set({ mapType }),
  toggleFlows: () => set((s) => ({ showFlows: !s.showFlows })),
  toggleRain: () => set((s) => ({ showRain: !s.showRain })),
  setView3d: (view3d) => set({ view3d }),
  fly: (target) => set({ flyTo: { ...target, nonce: ++nonce } }),
  setCopilotOpen: (copilotOpen) => set({ copilotOpen }),
  askCopilot: (text) => set({ copilotOpen: true, copilotAsk: { text, nonce: ++nonce } }),
  setTourStep: (tourStep) => set({ tourStep }),
  setTourAuto: (tourAuto) => set({ tourAuto }),
  setPlanCascade: (planCascade) => set({ planCascade }),
  setDrawerTab: (drawerTab) => set({ drawerTab }),
  autoAlert: (tankId, lang) => set({ alertAuto: { tankId, lang, nonce: ++nonce } }),
}));
