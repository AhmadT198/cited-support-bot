"use client";
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { isGliding, keepPlace, restorePlace, show, touchedSince } from "@/lib/glide";
import { askedAt, currentStep, unsure, wantsEmail } from "@/lib/guide";
import { useSession } from "@/lib/session";
import { HEADLINE, MAX_QUESTION, NOT_COVERED, ORDER, POLICY, SUGGESTIONS } from "@/lib/shop";
import { Guide } from "./guide";
import { Ticket } from "./ticket";

/** `guided`: with the demo's next step under the newest answer. The bubble on other websites has none. */
export function Chat({ guided = false }: { guided?: boolean }) {
  const { turns, demo, busy, customLeft, ask, notice, clearNotice, startOver, ready } = useSession();
  const [text, setText] = useState(""), [stuck, setStuck] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const last = turns.at(-1), step = guided ? currentStep(turns, demo) : null;

  useLayoutEffect(() => { if (ready) restorePlace(); }, [ready]);
  useEffect(keepPlace, []);

  // After every press: show what came of it and what is next. Never after a reload, which changes nothing.
  const news = [last?.key, last?.status, last?.handoff?.id, demo.uploaded?.at, demo.viewed, step].join();
  const seen = useRef<string | null>(null), pressed = useRef(0);
  useEffect(() => {
    if (!ready) return;
    const first = seen.current === null, old = seen.current;
    seen.current = news;
    if (old === news || (first && last?.status !== "waiting")) return;
    const go = () => {
      const next = box.current?.querySelector<HTMLElement>("[data-guide]") ?? undefined;
      const newest = [...(box.current?.querySelectorAll<HTMLElement>("[data-key]") ?? [])].at(-1);
      const result = newest?.querySelector<HTMLElement>("[data-handoff]") ?? newest;
      if (!newest || !result) return;
      // The pressed button is often gone by now: a keyboard user continues at the next one
      if (next && document.activeElement === document.body) { next.tabIndex = -1; next.focus({ preventScroll: true }); }
      show(result, next ?? result, last?.status === "waiting" ? undefined : newest);
    };
    const dialog = document.querySelector("dialog[open]"); // reading the source: after they close it
    if (!dialog) {
      pressed.current ||= Date.now(); // pressed on another page, which then opened this one
      // Asked at the last moment: they may scroll between this and the next frame
      const f = requestAnimationFrame(() => { if (!touchedSince(pressed.current)) go(); });
      return () => cancelAnimationFrame(f);
    }
    dialog.addEventListener("close", go, { once: true });
  }, [news, ready, last]);

  // The question box sticks only once the visitor scrolls, because a floating box would cover a tall answer. Next to
  // the guide it never does: it would cover the next step.
  useEffect(() => {
    const onScroll = () => { if (!isGliding()) setStuck(true); };
    addEventListener("scroll", onScroll, { passive: true });
    return () => removeEventListener("scroll", onScroll);
  }, []);
  const floats = stuck && !guided;

  const send = (q: string) => {
    if (!q.trim() || busy) return;
    setStuck(false); setText("");
    void ask(q);
  };
  const handing = step === "person" ? unsure(turns)?.key : undefined; // the guide has the button for this one
  const guideHas = step ? [HEADLINE, NOT_COVERED, ORDER.question] : [];
  const left = [...SUGGESTIONS, ORDER.question].filter((s) => !guideHas.includes(s) && !turns.some((t) => t.question === s));
  const upload = demo.uploaded && <p key="upload" className="glass notice" data-key="upload"><b>Version {demo.uploaded.version} replaces version {demo.uploaded.replaced} of the {POLICY}.</b> The bot uses it from now on.</p>;
  const before = turns.filter((t) => !demo.uploaded || askedAt(t) < demo.uploaded.at);
  return (
    <div className="chat" ref={box} onClickCapture={() => { pressed.current = Date.now(); }} onSubmitCapture={() => { pressed.current = Date.now(); }}>
      {notice && <p className="glass notice" role="status">{notice} <button className="link" onClick={clearNotice}>Close</button></p>}
      <div role="log" aria-label="Conversation" className="turns">
        {before.map((t) => <Ticket key={t.key} turn={t} offer={t.key !== handing} />)}
        {upload}
        {turns.slice(before.length).map((t) => <Ticket key={t.key} turn={t} offer={t.key !== handing} />)}
      </div>
      {guided && ready && <Guide />}
      <form className={floats ? "glass ask stuck" : "glass ask"} onSubmit={(e: FormEvent) => { e.preventDefault(); send(text); }}>
        <input aria-label="Your question" placeholder={guided ? "Or ask your own question" : "Ask the electronics shop"} value={text} maxLength={MAX_QUESTION}
          onChange={(e) => setText(e.target.value)} autoComplete="off" enterKeyHint="send" />
        <button className="btn" disabled={busy || !text.trim()}>Ask</button>
      </form>
      {customLeft !== null && <p className="glass left" role="status">{customLeft} custom question{customLeft === 1 ? "" : "s"} left today</p>}
      {wantsEmail(last) && step !== "order"
        ? <div className="tries glass"><p>This sample order belongs to:</p><ul><li><button className="try" disabled={busy} onClick={() => send(ORDER.email)}>{ORDER.email}</button></li></ul></div>
        : left.length > 0 && <div className="tries glass"><p>{turns.length || step ? "Try another question" : "Try a question"}</p>
          <ul>{left.map((s) => <li key={s}><button className="try" disabled={busy} onClick={() => send(s)}>{s}</button></li>)}</ul></div>}
      {turns.length > 0 && (step || !guided) && <p className="after"><button className="glass link pill" disabled={busy} onClick={startOver}>Start over</button></p>}
    </div>
  );
}
