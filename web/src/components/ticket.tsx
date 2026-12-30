"use client";
import { FileText } from "lucide-react";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import type { Citation } from "@/lib/api";
import { show } from "@/lib/glide";
import { useSession, type Turn } from "@/lib/session";
import { blocks, lastWord, place, type Span } from "@/lib/text";
import { useViewer } from "./viewer";

function Line({ spans, cites }: { spans: Span[]; cites: Citation[] }) {
  const view = useViewer();
  return spans.map((s, i) => {
    const next = spans[i + 1], prev = spans[i - 1];
    if ("text" in s) {
      const text = next && "cite" in next ? s.text.slice(0, s.text.length - lastWord(s.text).length) : s.text;
      return s.bold ? <strong key={i}>{text}</strong> : text;
    }
    const c = cites.find((x) => x.number === s.cite);
    const word = prev && "text" in prev ? lastWord(prev.text) : "";
    return <span key={i} className="mark">{word && prev && "text" in prev && prev.bold ? <strong>{word}</strong> : word}{c && <button className="chip" onClick={() => view(c)} aria-label={`Source ${c.number}: ${c.title}, ${c.heading}`}>{c.number}</button>}{s.after}</span>;
  });
}

function Answer({ text, cites }: { text: string; cites: Citation[] }) {
  return blocks(text).map((b, i) => {
    if (b.kind === "p") return <p key={i}><Line spans={b.spans} cites={cites} /></p>;
    const List = b.kind;
    return <List key={i}>{b.items.map((s, j) => <li key={j}><Line spans={s} cites={cites} /></li>)}</List>;
  });
}

function Stub({ turn }: { turn: Turn }) {
  const view = useViewer(), r = turn.reply;
  if (r?.order) return (
    <aside className="stub" aria-label="Order">
      <div><b>Order #{r.order.order_no}</b><span>{r.order.items}</span><span>Email checked</span></div>
    </aside>
  );
  if (!r?.citations.length) return null;
  const many = r.citations.length > 1;
  return (
    <aside className="stub" aria-label={many ? "Sources" : "Source"}>
      {r.citations.map((c) => (
        <div key={c.number}>
          <b>{many && `${c.number}. `}{c.title}</b>
          <span>{c.heading}</span>
          <span>{["Version " + c.version, place(c)].filter(Boolean).join(", ")}</span>
          <button className="view" onClick={() => view(c)} aria-label={`View document: ${c.title}`}><FileText aria-hidden /><span>View<span className="long"> document</span></span></button>
        </div>
      ))}
    </aside>
  );
}

function Person({ turn }: { turn: Turn }) {
  const { handOff } = useSession(), id = useId();
  const [open, setOpen] = useState(false), [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null), form = useRef<HTMLFormElement>(null), drawn = useRef(false);
  useEffect(() => {
    if (!open || !form.current) return;
    form.current.querySelector("input")?.focus({ preventScroll: true });
    show(form.current);
  }, [open]);
  if (turn.handoff) return (
    <div className="handoff" role="status" data-handoff>
      <h3>Saved for a person</h3>
      <p>{turn.handoff.delivered ? "The demo's support group on Telegram has received this:" : "This is a demo, so nobody will write back. A support agent would receive this:"}</p>
      <details open onToggle={(e) => { if (drawn.current && e.currentTarget.open) show(e.currentTarget); drawn.current = true; }}>
        <summary>What the agent sees</summary>
        <p>Contact: {turn.handoff.contact ?? "none left"}</p>
        <ol tabIndex={0} aria-label="The conversation so far">{turn.handoff.transcript.map((m, i) => <li key={i}><b>{m.role === "bot" ? "Bot" : "Customer"}:</b> {m.text.replace(/\s*\[\d+\]/g, "")}</li>)}</ol>
      </details>
    </div>
  );
  if (!open) return <button className="btn" onClick={() => setOpen(true)}>Talk to a person</button>;
  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const contact = String(new FormData(e.currentTarget).get("contact") ?? "").trim();
    setSending(true); setError(null);
    try { await handOff(turn.key, contact); } catch (x) { setError((x as Error).message); setSending(false); }
  };
  return (
    <form ref={form} className="contact" onSubmit={submit}>
      <label htmlFor={id}>How can a person reach you? (optional)</label>
      <div className="row">
        <input id={id} name="contact" maxLength={200} placeholder="Email or phone" autoComplete="off" />
        <button className="btn" disabled={sending}>{sending ? "Sending…" : "Send conversation"}</button>
      </div>
      <p className="small">Demo only: use a made-up address.</p>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}

/** `offer`: with the button for a person. */
export function Ticket({ turn, offer = true }: { turn: Turn; offer?: boolean }) {
  const { retry, busy } = useSession(), r = turn.reply;
  const stub = Boolean(r?.order || r?.citations.length);
  return (
    <article className={stub ? "ticket" : "ticket whole"} data-key={turn.key} aria-busy={turn.status === "waiting"}>
      <div className="glass body">
        <h2>{turn.question}</h2>
        <div className="reply">
        {turn.status === "waiting" && <p className="waiting"><i aria-hidden />Looking it up…</p>}
        {turn.status === "failed" && <>
          <p role="alert">{turn.error}</p>
          {!turn.final && <button className="btn" disabled={busy} onClick={() => retry(turn.key)}>Try again</button>}
        </>}
        {r && <Answer text={r.text} cites={r.citations} />}
        {r?.saved && <p className="small">Saved answer: the AI wrote it earlier for this suggested question.</p>}
        {r?.retry && <button className="btn quiet" disabled={busy} onClick={() => retry(turn.key)}>Try again</button>}
        {((offer && r?.offer_person) || turn.handoff) && <Person turn={turn} />}
        </div>
      </div>
      {stub && <Stub turn={turn} />}
    </article>
  );
}
