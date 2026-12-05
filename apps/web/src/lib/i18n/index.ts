import { useCallback } from "react";
import { useUi } from "../store";
import type { Lang } from "../types";
import { en, type MessageKey } from "./en";
import { si } from "./si";
import { ta } from "./ta";

const DICTS: Record<Lang, Partial<Record<MessageKey, string>>> = { en, si, ta };

export function translate(lang: Lang, key: MessageKey, vars?: Record<string, string | number>): string {
  const template = DICTS[lang][key] ?? en[key];
  if (!vars) return template;
  return template.replace(/\{(\w+)\}/g, (_, name: string) => (name in vars ? String(vars[name]) : `{${name}}`));
}

export function useT() {
  const lang = useUi((s) => s.lang);
  return useCallback((key: MessageKey, vars?: Record<string, string | number>) => translate(lang, key, vars), [lang]);
}

export type { MessageKey };
