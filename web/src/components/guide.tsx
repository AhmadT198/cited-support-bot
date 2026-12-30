"use client";
import { FileText, RotateCcw, Upload } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { currentStep, STEPS, stuck, unsure, wantsEmail, type Step } from "@/lib/guide";
import { useSession } from "@/lib/session";
import { HEADLINE, NOT_COVERED, ORDER } from "@/lib/shop";
import { useViewer } from "./viewer";

const TEXT: Record<Step, string> = {
  ask: "Ask about a return.",
  source: "Check where that answer comes from.",
  upload: "The shop has a newer returns policy: 30 days for opened items instead of 14. Give it to the bot.",
  again: "Ask the same question again and compare the answers.",
  order: "Track an order. The bot asks for the email address before it shows anything.",
  person: "Ask something the documents don't cover.",
};

/** What to do next, always right under the newest answer. The visitor can ignore it and ask anything. */
export function Guide() {
  const { turns, demo, busy, ask, uploadNewer, handOff, change, startOver } = useSession(), view = useViewer();
  const [error, setError] = useState<{ step: Step; text: string } | null>(null), [working, setWorking] = useState<string | null>(null);
  const step = currentStep(turns, demo), open = unsure(turns), off = busy || !!working;

  const run = async (label: string, act: () => Promise<unknown>) => {
    setWorking(label); setError(null);
    try { await act(); } catch (e) { if (step) setError({ step, text: (e as Error).message }); } finally { setWorking(null); }
  };
  if (!step) return (
    <section className="glass guide" data-guide="end" aria-label="Demo">
      <p className="step"><Progress at={STEPS.length} />Demo finished</p>
      <p><b>{demo.person === "refused"
        ? "That's the whole demo. The request for a person wasn't sent, because the demo's limit is reached."
        : "That's the whole demo."}</b> You can still ask your own questions.</p>
      <div className="row"><Link className="btn" href="/results">See the results</Link>
        <button className="btn quiet" disabled={off} onClick={startOver}><RotateCcw aria-hidden />Start over</button></div>
    </section>
  );
  const question = (q: string) => <button className="btn" disabled={off} onClick={() => void ask(q)}>{q}</button>;
  const source = turns.findLast((t) => t.question === HEADLINE && t.reply?.kind === "answer")?.reply?.citations[0];
  const email = step === "order" && wantsEmail(turns.at(-1)), hand = step === "person" && open;
  return (
    <section className="glass guide" data-guide={step} aria-label="Next step in the demo">
      <p className="step"><Progress at={STEPS.indexOf(step)} />Step {STEPS.indexOf(step) + 1} of {STEPS.length}</p>
      <p><b>{email ? "This sample order belongs to Sam. Enter Sam's email address." : hand ? "The bot isn't sure, so it doesn't guess. Pass the conversation to a person." : TEXT[step]}</b></p>
      <div className="row">
        {(step === "ask" || step === "again") && question(HEADLINE)}
        {step === "source" && source && <button className="btn" disabled={off} onClick={() => view(source)}><FileText aria-hidden />View the returns policy</button>}
        {step === "upload" && <button className="btn" disabled={off} onClick={() => run("Reading the new policy…", uploadNewer)}><Upload aria-hidden />Upload version 3</button>}
        {step === "order" && question(email ? ORDER.email : ORDER.question)}
        {step === "person" && (hand
          ? <button className="btn" disabled={off} onClick={() => run("Sending…", () => handOff(open.key, "").catch((e) => { change({ person: "refused" }); throw e; }))}>Pass it to a person</button>
          : question(NOT_COVERED))}
        {(stuck(step, turns) || error?.step === step) && <button className="link" disabled={off} onClick={() => { setError(null); change({ skipped: [...(demo.skipped ?? []), step] }); }}>Skip this step</button>}
      </div>
      {working && <p className="waiting" role="status"><i aria-hidden />{working}</p>}
      {error?.step === step && <p role="alert">{error.text}</p>}
    </section>
  );
}

// One drawing, because six separate boxes were rounded to different heights on some screens
const Progress = ({ at }: { at: number }) => <svg className="dots" viewBox="0 0 136 10" aria-hidden>{STEPS.map((s, i) => <rect key={s} x={1 + i * 23} y={1.5} width={18} height={7} rx={3.5} data-at={i < at ? "done" : i === at ? "now" : undefined} />)}</svg>;
