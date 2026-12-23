"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSession } from "@/lib/session";
import { MAX_QUESTION, ORDER, SUGGESTIONS } from "@/lib/shop";
import { Ticket } from "./ticket";

export function Chat() {
  const { turns, busy, customLeft, ask, notice, clearNotice, startOver, ready } = useSession();
  const [text, setText] = useState(""), [stuck, setStuck] = useState(false);
  const list = useRef<HTMLDivElement>(null), quietUntil = useRef(0);
  const last = turns.at(-1);

  // Bring a new question, and then its answer, into view. The box sticks only once the visitor
  // scrolls, because a floating box would cover a tall answer.
  const shown = useRef<string | null>(null);
  useEffect(() => {
    if (!last || !ready) return;
    const now = `${last.key}:${last.status}`;
    if (shown.current === null && last.status !== "waiting") { shown.current = now; return; } // restored, not new
    if (shown.current === now) return;
    shown.current = now;
    quietUntil.current = Date.now() + 900;
    const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
    list.current?.querySelector(`[data-key="${last.key}"]`)?.scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" });
  }, [last, ready]);
  useEffect(() => {
    const onScroll = () => { if (Date.now() > quietUntil.current) setStuck(true); };
    addEventListener("scroll", onScroll, { passive: true });
    return () => removeEventListener("scroll", onScroll);
  }, []);

  const send = (q: string) => {
    if (!q.trim() || busy) return;
    setStuck(false); setText("");
    void ask(q);
  };
  const left = [...SUGGESTIONS, ORDER.question].filter((s) => !turns.some((t) => t.question === s));
  const wantsEmail = last?.reply?.kind === "question" && /email address did you use/.test(last.reply.text);
  return (
    <div className="chat">
      {notice && <p className="glass notice" role="status">{notice} <button className="link" onClick={clearNotice}>Close</button></p>}
      <div ref={list} role="log" aria-label="Conversation" className="turns">
        {turns.map((t) => <Ticket key={t.key} turn={t} />)}
      </div>
      <form className={stuck ? "glass ask stuck" : "glass ask"} onSubmit={(e: FormEvent) => { e.preventDefault(); send(text); }}>
        <input aria-label="Your question" placeholder="Ask the camping shop" value={text} maxLength={MAX_QUESTION}
          onChange={(e) => setText(e.target.value)} autoComplete="off" enterKeyHint="send" />
        <button className="btn" disabled={busy || !text.trim()}>Ask</button>
      </form>
      {customLeft !== null && <p className="glass left" role="status">{customLeft} custom question{customLeft === 1 ? "" : "s"} left today</p>}
      {wantsEmail
        ? <div className="tries glass"><p>This sample order belongs to:</p><ul><li><button className="try" disabled={busy} onClick={() => send(ORDER.email)}>{ORDER.email}</button></li></ul></div>
        : left.length > 0 && <div className="tries glass"><p>{turns.length ? "Try another question" : "Try a question"}</p>
          <ul>{left.map((s) => <li key={s}><button className="try" disabled={busy} onClick={() => send(s)}>{s}</button></li>)}</ul></div>}
      {turns.length > 0 && <p className="after"><button className="glass link pill" disabled={busy} onClick={startOver}>Start over</button></p>}
    </div>
  );
}
