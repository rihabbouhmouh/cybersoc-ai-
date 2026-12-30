import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMatch } from "react-router-dom";
import { api, unwrap } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { ErrorNotice } from "./ErrorNotice";

const MAX_QUESTION = 600;
type Exchange = { question: string; answer: string };

// Mount only for authenticated analyst/admin sessions. The backend independently checks roles.
export function ChatAssistant() {
  const { session } = useAuth();
  const incident = useMatch("/incidents/:incidentId");
  if (!session || (session.role !== "analyst" && session.role !== "admin")) return null;
  const incidentId = incident?.params.incidentId;
  // A route or user change destroys all draft/answer state; no cross-incident conversation replay.
  return <ChatLauncher key={JSON.stringify([session.userId, session.role, incidentId])} incidentId={incidentId} />;
}

function ChatLauncher({ incidentId }: { incidentId?: string }) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  function close() {
    setOpen(false);
    requestAnimationFrame(() => trigger.current?.focus());
  }
  return (
    <>
      <button ref={trigger} type="button" className="primary chat-launcher" aria-expanded={open}
        aria-controls={open ? "soc-assistant" : undefined} onClick={() => setOpen(v => !v)}>
        <span className="chat-symbol" aria-hidden="true" />{open ? "Hide assistant" : "SOC Assistant"}
      </button>
      {open && <ChatPanel incidentId={incidentId} onClose={close} />}
    </>
  );
}

function ChatPanel({ incidentId, onClose }: { incidentId?: string; onClose: () => void }) {
  const [question, setQuestion] = useState("");
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const active = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const output = useRef<HTMLDivElement>(null);
  useEffect(() => {
    input.current?.focus();
    return () => { active.current?.abort(); };
  }, []);
  useEffect(() => { if (output.current) output.current.scrollTop = output.current.scrollHeight; }, [exchanges, pending]);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = question.trim();
    if (!text || text.length > MAX_QUESTION || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setPending(true);
    setError(null);
    try {
      const result = await unwrap(api.POST("/api/v1/chat", {
        body: { question: text, incident_id: incidentId ?? null }, signal: controller.signal,
      }));
      if (!controller.signal.aborted) {
        setExchanges(previous => [...previous, { question: text, answer: result.answer }].slice(-8));
        setQuestion("");
      }
    } catch (err) {
      if (!controller.signal.aborted) setError(err);
    } finally {
      if (active.current === controller) active.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <aside id="soc-assistant" className="chat-panel" aria-labelledby="soc-assistant-title"
      onKeyDown={e => { if (e.key === "Escape") onClose(); }}>
      <div className="chat-header">
        <div><h2 id="soc-assistant-title">SOC Assistant</h2><span className="small muted">Qwen · read-only</span></div>
        <button type="button" aria-label="Close assistant" onClick={onClose}>Close</button>
      </div>
      <div className="chat-context small">{incidentId ? `Context: ${incidentId}` : "General SOC questions"}</div>
      <div className="chat-messages" ref={output} role="log" aria-live="polite" aria-label="Assistant conversation">
        {exchanges.length === 0 && <p className="muted">{incidentId
          ? "Ask about the investigation, its evidence or proposed actions."
          : "Ask about defensive security concepts or SOC workflows."}</p>}
        {exchanges.map((exchange, index) => <div className="chat-exchange" key={index}>
          <div className="chat-question"><span className="small">You</span><p>{exchange.question}</p></div>
          <div className="chat-answer"><span className="small muted">Assistant</span><p>{exchange.answer}</p></div>
        </div>)}
        {pending && <p className="muted" role="status">Generating answer…</p>}
        {error != null && <ErrorNotice error={error} title="Assistant could not answer" />}
      </div>
      <form className="chat-form" onSubmit={send}>
        <label htmlFor="chat-question">Ask a question</label>
        <textarea id="chat-question" ref={input} value={question} maxLength={MAX_QUESTION} rows={3}
          disabled={pending} onChange={e => setQuestion(e.target.value)} placeholder="What does this evidence mean?" />
        <div className="row"><span className="small muted">{question.length}/{MAX_QUESTION}</span>
          <button type="submit" className="primary" disabled={pending || !question.trim()}>Send</button></div>
        <p className="muted small">Each question uses fresh context, without conversation memory. Verify AI answers; never enter credentials.</p>
      </form>
    </aside>
  );
}
