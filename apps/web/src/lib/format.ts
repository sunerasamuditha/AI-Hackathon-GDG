import type { Lang, RiskCode, TankStatic } from "./types";

const LOCALES: Record<Lang, string> = { en: "en-LK", si: "si-LK", ta: "ta-LK" };

export function fmtNumber(value: number | null | undefined, lang: Lang, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat(LOCALES[lang], { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(value);
}

/** Cubic metres shown in the most readable unit (m³, thousand m³, million m³). */
export function fmtVolume(m3: number | null | undefined, lang: Lang): string {
  if (m3 === null || m3 === undefined) return "—";
  const abs = Math.abs(m3);
  if (abs >= 1e6) return `${fmtNumber(m3 / 1e6, lang, 1)} million m³`;
  if (abs >= 1e4) return `${fmtNumber(m3 / 1e3, lang, 0)} thousand m³`;
  return `${fmtNumber(m3, lang, 0)} m³`;
}

export function fmtDateTime(iso: string, lang: Lang): string {
  const d = new Date(iso.length <= 16 ? `${iso}:00+05:30` : iso);
  return new Intl.DateTimeFormat(LOCALES[lang], {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Colombo",
  }).format(d);
}

export function fmtDate(iso: string, lang: Lang): string {
  const d = new Date(iso.length <= 16 ? `${iso}:00+05:30` : iso);
  return new Intl.DateTimeFormat(LOCALES[lang], { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Colombo" }).format(d);
}

export function tankName(t: Pick<TankStatic, "name_en" | "name_si" | "name_ta">, lang: Lang): string {
  if (lang === "si" && t.name_si) return t.name_si;
  if (lang === "ta" && t.name_ta) return t.name_ta;
  return t.name_en;
}

export const RISK_KEYS = ["nominal", "watch", "warning", "critical"] as const;

export function riskVar(code: RiskCode | undefined): string {
  return `var(--risk-${code ?? 0})`;
}

/** Map fill colour for a tank: risk colour, with water depth hinted by fill percentage. */
export function tankFill(code: RiskCode, regime: "maha_cyclone" | "yala_drought"): string {
  const flood = ["#2fa874", "#e0b400", "#f07c1f", "#e5383b"];
  const drought = ["#2fa874", "#d9b44a", "#c77b2c", "#a83b2a"];
  return (regime === "yala_drought" ? drought : flood)[code];
}

export function hoursLabel(h: number | null | undefined, lang: Lang): string {
  if (h === null || h === undefined) return "—";
  if (h >= 48) return `${fmtNumber(h / 24, lang, 1)} d`;
  return `${fmtNumber(h, lang, 0)} h`;
}
