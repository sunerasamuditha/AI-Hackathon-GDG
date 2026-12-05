import { Link, useLocation } from "wouter";
import { useEffect, useState } from "react";
import { Menu, MessageCircle, Moon, PlayCircle, Sun, X } from "lucide-react";
import { useT } from "../lib/i18n";
import { useUi } from "../lib/store";
import type { Lang } from "../lib/types";

const LANGS: { code: Lang; label: string }[] = [
  { code: "en", label: "EN" },
  { code: "si", label: "සිං" },
  { code: "ta", label: "த" },
];

export function TopBar() {
  const t = useT();
  const [location] = useLocation();
  const { lang, setLang, theme, setTheme, copilotOpen, setCopilotOpen, setStoryStep } = useUi();
  const isDark = theme === "dark" || (theme === "system" && window.matchMedia("(prefers-color-scheme: dark)").matches);
  const nav = [
    { href: "/", label: t("nav.map") },
    { href: "/plan", label: t("nav.plan") },
    { href: "/field", label: t("nav.field") },
    { href: "/lab", label: t("nav.lab") },
  ];

  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [location]);

  return (
    <header className="topbar">
      <button type="button" className="btn btn-icon btn-ghost menu-btn" aria-label={t("nav.menu")} aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>
        {menuOpen ? <X size={19} /> : <Menu size={19} />}
      </button>
      {menuOpen && (
        <nav className="mobile-menu" aria-label="Main">
          {nav.map((n) => (
            <Link key={n.href} href={n.href} aria-current={location === n.href ? "page" : undefined}>
              {n.label}
            </Link>
          ))}
          {location === "/" && (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                setMenuOpen(false);
                setStoryStep(0);
              }}
            >
              <PlayCircle size={16} aria-hidden="true" /> {t("nav.story")}
            </button>
          )}
        </nav>
      )}
      <Link href="/" className="brand" aria-label={t("brand.name")}>
        <span className="brand-mark" aria-hidden="true">
          <svg width="20" height="20" viewBox="0 0 64 64" fill="none" stroke="currentColor" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round">
            <path d="M8 40c6 0 6-6 12-6s6 6 12 6 6-6 12-6 6 6 12 6" />
            <path d="M14 24 32 12l18 12" />
          </svg>
        </span>
        <span className="brand-text">
          <span className="brand-name">{t("brand.name")}</span>
          <span className="brand-tag">{t("brand.tagline")}</span>
        </span>
      </Link>
      <nav className="nav" aria-label="Main">
        {nav.map((n) => (
          <Link key={n.href} href={n.href} aria-current={location === n.href ? "page" : undefined}>
            {n.label}
          </Link>
        ))}
      </nav>
      <div className="topbar-spacer" />
      <div className="topbar-actions">
        {location === "/" && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => setStoryStep(0)}>
            <PlayCircle size={16} aria-hidden="true" />
            <span className="hide-sm">{t("nav.story")}</span>
          </button>
        )}
        <div className="segmented" role="group" aria-label={t("lang.label")}>
          {LANGS.map((l) => (
            <button key={l.code} type="button" aria-pressed={lang === l.code} onClick={() => setLang(l.code)} lang={l.code}>
              {l.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="btn btn-icon btn-ghost"
          aria-label={t("theme.toggle")}
          onClick={() => setTheme(isDark ? "light" : "dark")}
        >
          {isDark ? <Sun size={17} /> : <Moon size={17} />}
        </button>
        <button type="button" className="btn btn-primary btn-sm" aria-pressed={copilotOpen} onClick={() => setCopilotOpen(!copilotOpen)}>
          <MessageCircle size={16} aria-hidden="true" />
          <span className="hide-sm">{t("nav.ask")}</span>
        </button>
      </div>
    </header>
  );
}
