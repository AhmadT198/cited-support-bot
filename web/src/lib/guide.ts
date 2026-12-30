import type { Turn } from "./session";
import { HEADLINE, NOT_COVERED, ORDER } from "./shop";

/** What the demo remembers besides the conversation. Times are in ms, like the start of a turn's key. */
export type Demo = {
  viewed?: boolean; // opened the returns policy
  uploaded?: { at: number; version: number; replaced: number };
  person?: "refused"; // asking for a person was turned down, for example because of the hourly limit
  skipped?: Step[];
};
export const STEPS = ["ask", "source", "upload", "again", "order", "person"] as const;
export type Step = (typeof STEPS)[number];

export const askedAt = (t: Turn) => parseFloat(t.key);
export const wantsEmail = (t: Turn | undefined) => t?.reply?.kind === "question" && /email address did you use/.test(t.reply.text);

/** The step to do now, worked out from what has really happened. Null: all done. */
export function currentStep(turns: Turn[], demo: Demo): Step | null {
  const answered = turns.filter((t) => t.question === HEADLINE && t.reply?.kind === "answer");
  const done: Record<Step, boolean> = {
    ask: answered.length > 0,
    source: !!demo.viewed,
    upload: !!demo.uploaded,
    again: answered.some((t) => askedAt(t) > (demo.uploaded?.at ?? Infinity)),
    order: turns.some((t) => t.reply?.order),
    person: demo.person === "refused" || turns.some((t) => t.handoff),
  };
  return STEPS.find((s) => !done[s] && !demo.skipped?.includes(s)) ?? null;
}

/** The unanswered question a person could take over, if there is one. */
export const unsure = (turns: Turn[]) => turns.findLast((t) => t.reply?.kind === "not_sure");

/** The last try at this step didn't work, so the visitor may go past it. */
export function stuck(step: Step, turns: Turn[]): boolean {
  const asks: Partial<Record<Step, string>> = { ask: HEADLINE, again: HEADLINE, order: ORDER.question, person: NOT_COVERED };
  const last = turns.at(-1);
  return !!last && last.question === asks[step] && (last.status === "failed" || last.reply?.kind === "unavailable" || last.reply?.kind === "used_up");
}
