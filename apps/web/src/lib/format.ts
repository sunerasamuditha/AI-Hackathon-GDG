import { translate } from "./i18n";
import type { Lang, RiskCode, TankStatic } from "./types";

const LOCALES: Record<Lang, string> = { en: "en-LK", si: "si-LK", ta: "ta-LK" };

export function fmtNumber(value: number | null | undefined, lang: Lang, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return new Intl.NumberFormat(LOCALES[lang], { maximumFractionDigits: digits, minimumFractionDigits: 0 }).format(value);
}

/** A number and its unit, kept apart so a KPI tile can show the number large and the unit small. */
export interface Parts {
  value: string;
  unit: string;
}

/** Cubic metres in the most readable unit (m³, thousand m³, million m³), in the reader's language. */
export function volumeParts(m3: number | null | undefined, lang: Lang): Parts {
  if (m3 === null || m3 === undefined) return { value: "—", unit: "" };
  const abs = Math.abs(m3);
  if (abs >= 1e6) return { value: fmtNumber(m3 / 1e6, lang, 1), unit: translate(lang, "unit.million_m3.short") };
  if (abs >= 1e4) return { value: fmtNumber(m3 / 1e3, lang, 0), unit: translate(lang, "unit.thousand_m3.short") };
  return { value: fmtNumber(m3, lang, 0), unit: "m³" };
}

export function fmtVolume(m3: number | null | undefined, lang: Lang): string {
  if (m3 === null || m3 === undefined) return "—";
  const abs = Math.abs(m3);
  if (abs >= 1e6) return translate(lang, "unit.million_m3", { n: fmtNumber(m3 / 1e6, lang, 1) });
  if (abs >= 1e4) return translate(lang, "unit.thousand_m3", { n: fmtNumber(m3 / 1e3, lang, 0) });
  return `${fmtNumber(m3, lang, 0)} m³`;
}

/** A duration in hours, or days from two days up. */
export function durationParts(h: number | null | undefined, lang: Lang): Parts {
  if (h === null || h === undefined) return { value: "—", unit: "" };
  if (h >= 48) return { value: fmtNumber(h / 24, lang, 1), unit: translate(lang, "unit.days.short") };
  return { value: fmtNumber(h, lang, 0), unit: translate(lang, "unit.hours.short") };
}

export function hoursLabel(h: number | null | undefined, lang: Lang): string {
  if (h === null || h === undefined) return "—";
  if (h >= 48) return translate(lang, "unit.days", { n: fmtNumber(h / 24, lang, 1) });
  return translate(lang, "unit.hours", { n: fmtNumber(h, lang, 0) });
}

/** A missing or malformed time shows a dash instead of throwing (Intl throws RangeError on an invalid Date). */
function valid(d: Date): boolean {
  return !Number.isNaN(d.getTime());
}

export function fmtDateTime(iso: string, lang: Lang): string {
  const d = new Date(iso.length <= 16 ? `${iso}:00+05:30` : iso);
  if (!iso || !valid(d)) return "—";
  return new Intl.DateTimeFormat(LOCALES[lang], {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Asia/Colombo",
  }).format(d);
}

export function fmtDate(iso: string, lang: Lang): string {
  const d = new Date(iso.length === 10 ? `${iso}T12:00:00+05:30` : iso.length <= 16 ? `${iso}:00+05:30` : iso);
  if (!iso || !valid(d)) return "—";
  return new Intl.DateTimeFormat(LOCALES[lang], { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Colombo" }).format(d);
}

export function fmtTime(iso: string, lang: Lang): string {
  const d = new Date(iso);
  if (!iso || !valid(d)) return "—";
  return new Intl.DateTimeFormat(LOCALES[lang], { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Colombo" }).format(d);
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
