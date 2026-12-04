import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/ds.css";
import { App } from "./App";

// Apply persisted color-scheme override to <meta name="color-scheme"> immediately before first paint
try {
  const stored = window.localStorage.getItem("color-scheme");
  const meta = document.querySelector<HTMLMetaElement>('meta[name="color-scheme"]');
  if (meta && (stored === "light" || stored === "dark")) {
    meta.content = stored;
  }
} catch {
  // Ignore storage restrictions; fallback stays "light dark" (OS preference)
}

const rootEl = document.getElementById("root");
if (!rootEl) {
  throw new Error("Root element #root not found in index.html");
}

createRoot(rootEl).render(
  <StrictMode>
    <App />
  </StrictMode>
);
