import { Fragment, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { RotateCcw, Send, Sparkles, X } from "lucide-react";
import { ApiError, postJson } from "../../lib/api";
import { useT, type MessageKey } from "../../lib/i18n";
import { useUi } from "../../lib/store";

interface CopilotAnswer {
  text: string;
  tools: string[];
  model: string;
  framework: string;
}

interface Msg {
  role: "user" | "bot";
  text: string;
  tools?: string[];
  error?: boolean;
}

function newSessionId(): string {
  return crypto.randomUUID().replace(/-/g, "").slice(0, 24);
}

function sessionId(): string {
  try {
    const existing = window.sessionStorage.getItem("ellanga.copilot");
    if (existing) return existing;
    const id = newSessionId();
    window.sessionStorage.setItem("ellanga.copilot", id);
    return id;
  } catch {
    return newSessionId();
  }
}

/** Minimal, safe rendering of the assistant's markdown: **bold**, `code` and "- " bullet lines. */
function inline(text: string): ReactNode[] {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={i}>{part.slice(1, -1)}</code>;
    return <Fragment key={i}>{part.replace(/\*([^*]+)\*/g, "$1")}</Fragment>;
  });
}

function Rich({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];
  const flush = () => {
    if (bullets.length) {
      blocks.push(
        <ul key={`ul-${blocks.length}`}>
          {bullets.map((b, i) => (
            <li key={i}>{inline(b)}</li>
          ))}
        </ul>,
      );
      bullets = [];
    }
  };
  for (const line of text.split("\n")) {
    const m = /^\s*[-*•]\s+(.*)$/.exec(line);
    if (m) bullets.push(m[1]);
    else {
      flush();
      if (line.trim()) blocks.push(<p key={`p-${blocks.length}`}>{inline(line)}</p>);
    }
  }
  flush();
  return <>{blocks}</>;
}

let lastAskNonce = 0;

export default function CopilotPanel() {
  const t = useT();
  const { lang, setCopilotOpen } = useUi();
  const [session, setSession] = useState(sessionId);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [model, setModel] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    // During the guided tour the presenter's arrow keys must keep working, so the input is not focused
    if (useUi.getState().tourStep === null) inputRef.current?.focus();
  }, []);
  // A question handed over by the guided tour is asked once (also under React's double-run of effects).
  const pending = useUi((s) => s.copilotAsk);
  useEffect(() => {
    if (!pending || pending.nonce <= lastAskNonce) return;
    lastAskNonce = pending.nonce;
    useUi.setState({ copilotAsk: null });
    void ask(pending.text);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending?.nonce]);
  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight, behavior: "smooth" });
  }, [msgs, busy]);

  const ask = async (text: string) => {
    const message = text.trim();
    if (!message || busy) return;
    setDraft("");
    setMsgs((m) => [...m, { role: "user", text: message }]);
    setBusy(true);
    try {
      const a = await postJson<CopilotAnswer>("/api/copilot", { message, lang, session_id: session });
      setModel(a.model);
      setMsgs((m) => [...m, { role: "bot", text: a.text || "…", tools: a.tools }]);
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : String(err);
      setMsgs((m) => [...m, { role: "bot", text: t("copilot.error", { message: msg }), error: true }]);
    } finally {
      setBusy(false);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void ask(draft);
  };

  const restart = () => {
    const id = newSessionId();
    try {
      window.sessionStorage.setItem("ellanga.copilot", id);
    } catch {
      /* session storage unavailable; the new id lasts for this panel */
    }
    setSession(id);
    setMsgs([]);
  };

  return (
    <aside className="float copilot" aria-label={t("copilot.title")}>
      <header className="copilot-head">
        <div>
          <strong>{t("copilot.title")}</strong>
          <div className="xs muted">{t("copilot.via", { model: model ?? "gemini-4-hydrogen" })}</div>
        </div>
        <div style={{ display: "flex", gap: 4 }}>
          <button type="button" className="btn btn-icon btn-ghost" aria-label={t("copilot.clear")} title={t("copilot.clear")} onClick={restart}>
            <RotateCcw size={16} />
          </button>
          <button type="button" className="btn btn-icon btn-ghost" aria-label={t("common.close")} onClick={() => setCopilotOpen(false)}>
            <X size={17} />
          </button>
        </div>
      </header>
      <div className="copilot-log" ref={logRef} aria-live="polite">
        {msgs.length === 0 && (
          <div className="copilot-empty">
            <p className="small muted" style={{ margin: 0 }}>
              <Sparkles size={14} aria-hidden="true" style={{ verticalAlign: "-2px" }} /> {t("copilot.intro")}
            </p>
            {(["copilot.suggest.1", "copilot.suggest.2", "copilot.suggest.3"] as MessageKey[]).map((k) => (
              <button key={k} type="button" className="suggestion" onClick={() => void ask(t(k))}>
                {t(k)}
              </button>
            ))}
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={`msg ${m.role}${m.error ? " error" : ""}`}>
            {m.role === "bot" ? <Rich text={m.text} /> : m.text}
            {m.tools && m.tools.length > 0 && <div className="msg-tools">{t("copilot.tools", { tools: m.tools.join(", ") })}</div>}
          </div>
        ))}
        {busy && <div className="msg bot muted">{t("copilot.thinking")}</div>}
      </div>
      <form className="copilot-form" onSubmit={submit}>
        <label className="sr-only" htmlFor="copilot-input">
          {t("copilot.placeholder")}
        </label>
        <input id="copilot-input" ref={inputRef} className="input" placeholder={t("copilot.placeholder")} value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={1000} />
        <button type="submit" className="btn btn-primary btn-icon" aria-label={t("copilot.send")} disabled={busy || !draft.trim()}>
          <Send size={16} />
        </button>
      </form>
    </aside>
  );
}
