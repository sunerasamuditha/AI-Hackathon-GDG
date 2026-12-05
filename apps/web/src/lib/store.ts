import { create } from "zustand";
import type { Lang, PlanMode } from "./types";

type Theme = "system" | "light" | "dark";
type MapType = "hybrid" | "satellite" | "terrain" | "roadmap";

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
  copilotOpen: boolean;
  storyStep: number | null;
  setLang: (lang: Lang) => void;
  setTheme: (theme: Theme) => void;
  setScenario: (key: string) => void;
  setTimeIndex: (i: number) => void;
  setPlaying: (p: boolean) => void;
  setMode: (m: PlanMode) => void;
  selectTank: (id: string | null) => void;
  setMapType: (t: MapType) => void;
  toggleFlows: () => void;
  setCopilotOpen: (open: boolean) => void;
  setStoryStep: (step: number | null) => void;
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
  copilotOpen: false,
  storyStep: null,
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
  selectTank: (selectedTankId) => set({ selectedTankId }),
  setMapType: (mapType) => set({ mapType }),
  toggleFlows: () => set((s) => ({ showFlows: !s.showFlows })),
  setCopilotOpen: (copilotOpen) => set({ copilotOpen }),
  setStoryStep: (storyStep) => set({ storyStep }),
}));
