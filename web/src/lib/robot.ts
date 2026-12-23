import { ApiError } from "./api";

/** Cloudflare Turnstile. It usually passes unseen; now and then the visitor ticks a box. */
type Turnstile = { render: (el: HTMLElement, o: Record<string, unknown>) => string; remove: (id: string) => void };
declare global { interface Window { turnstile?: Turnstile } }

const SITE_KEY = process.env.NEXT_PUBLIC_TURNSTILE_SITE_KEY;
const SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
const NOT_LOADED = "The robot check couldn't be loaded. An ad blocker, a VPN or a weak connection can cause that. Please try again.";
const NOT_PASSED = "The robot check didn't finish. Please try again. Another browser, or turning off a VPN, can help.";
const NOT_SET_UP = "The robot check isn't set up correctly for this address. That's a problem on our side.";
const LIMIT_MS = 90_000; // long enough to notice and tick the box

export type Step = "idle" | "checking" | "tick";
let step: Step = "idle", box: HTMLElement | null = null, loading: Promise<Turnstile> | null = null;
const listeners = new Set<() => void>();
const show = (s: Step) => { step = s; listeners.forEach((f) => f()); };
export const watch = (f: () => void) => { listeners.add(f); return () => { listeners.delete(f); }; };
export const current = () => step;
export const setBox = (el: HTMLElement | null) => { box = el; };

function load(): Promise<Turnstile> {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  loading ??= new Promise<Turnstile>((done, fail) => {
    const s = document.createElement("script");
    s.src = SCRIPT;
    s.async = true;
    s.onload = () => (window.turnstile ? done(window.turnstile) : fail(new ApiError(0, NOT_LOADED)));
    s.onerror = () => { s.remove(); fail(new ApiError(0, NOT_LOADED)); };
    document.head.appendChild(s);
  }).catch((e) => { loading = null; throw e; });
  return loading;
}

/** Resolves with a pass that works once, or with nothing when no check is set up (a local copy). */
export async function passRobotCheck(): Promise<string | undefined> {
  if (!SITE_KEY) return undefined;
  show("checking");
  let id: string | undefined, timer: ReturnType<typeof setTimeout> | undefined, t: Turnstile | undefined;
  try {
    t = await load();
    const el = box?.appendChild(document.createElement("div"));
    if (!el) throw new ApiError(0, NOT_LOADED);
    return await new Promise<string>((done, fail) => {
      timer = setTimeout(() => fail(new ApiError(0, NOT_PASSED)), LIMIT_MS);
      id = t!.render(el, {
        sitekey: SITE_KEY, appearance: "interaction-only", retry: "never",
        size: innerWidth < 340 ? "compact" : "normal", // the normal box is 300 px wide
        callback: done,
        "before-interactive-callback": () => show("tick"),
        "after-interactive-callback": () => show("checking"),
        "error-callback": (code?: unknown) => { fail(new ApiError(0, String(code).startsWith("11") ? NOT_SET_UP : NOT_PASSED)); return true; },
      });
    });
  } finally {
    clearTimeout(timer);
    if (id !== undefined) t?.remove(id);
    box?.replaceChildren();
    show("idle");
  }
}
