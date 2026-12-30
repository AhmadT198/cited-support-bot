// Every move the page makes by itself. One loop chases the latest target and keeps its speed when the target changes,
// so an answer that arrives mid-move never makes the page stop, restart or jump. Any touch of the page ends it.
// Adapted from Lead Router's follow-card.ts.

const TAKEN = ["wheel", "touchstart", "pointerdown", "keydown"]; // any of these: the visitor has the page
const EDGE = 20; // room left above or below what is shown
const STIFF = 6; // how eagerly it follows: a short way takes about half a second

const calm = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

let target: (() => number) | null = null; // how far to go from here, measured afresh in every frame
let arrive: (() => void) | null = null;
let hands: AbortController | null = null;

let touched = 0;
if (typeof window !== "undefined") for (const e of TAKEN) addEventListener(e, () => { touched = Date.now(); }, { passive: true, capture: true });
/** The visitor has scrolled, pressed or typed something since then: they are on to something else. */
export const touchedSince = (time: number) => touched > time;

/** The page is moving by itself, so this scrolling is not the visitor's. */
export const isGliding = () => target !== null;

function stop() {
  hands?.abort();
  target = arrive = hands = null;
}

function chase(by: () => number, then: () => void) {
  const running = target !== null;
  target = by; arrive = then;
  if (running) return; // the loop below picks up the new target, at the speed it has
  hands = new AbortController();
  for (const e of TAKEN) addEventListener(e, stop, { signal: hands.signal, passive: true });
  let y = scrollY, speed = 0, last = performance.now();
  const step = (now: number) => {
    if (!target) return;
    if (Math.abs(scrollY - y) > 2) y = scrollY; // the layout moved the page
    const end = document.documentElement.scrollHeight - innerHeight;
    const goal = Math.min(end, Math.max(0, scrollY + target()));
    if (calm()) { y = goal; speed = 0; }
    else { // a critically damped spring: it doesn't overshoot
      const dt = Math.min(0.05, Math.max(0, now - last) / 1000), d = y - goal, k = (speed + STIFF * d) * dt, e = Math.exp(-STIFF * dt);
      speed = (speed - STIFF * k) * e;
      y = goal + (d + k) * e;
    }
    last = now;
    scrollTo({ top: y, behavior: "instant" });
    if (Math.abs(y - goal) < 1 && Math.abs(speed) < 8) { const done = arrive; stop(); done?.(); return; }
    requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

/** On phones the next step is pinned to the bottom of the screen and covers the page there: its height, or 0. */
export function pinned(): number {
  const dock = document.querySelector("[data-dock]");
  return dock && getComputedStyle(dock).position === "fixed" ? dock.getBoundingClientRect().height : 0;
}

/** How far to move so that `first` to `last` shows: not at all if it does. Too tall for the window: from its top. */
function gap(first: Element, last: Element): number {
  const top = first.getBoundingClientRect().top, bottom = last.getBoundingClientRect().bottom;
  const floor = innerHeight - pinned();
  if (bottom - top > floor - 2 * EDGE || top < EDGE) return top - EDGE;
  return Math.max(0, bottom - floor + EDGE);
}

/** Brings a result and what comes after it into view, then lets `light` glow. */
export function show(first: HTMLElement, last: HTMLElement = first, light?: HTMLElement) {
  chase(() => (first.isConnected && last.isConnected ? gap(first, last) : 0), () => { if (light?.isConnected) glow(light); });
}

const PLACE = "cited-place";
/** Remembers where the page is when it is left. */
export function keepPlace() {
  const save = () => { try { sessionStorage.setItem(PLACE, String(scrollY)); } catch {} };
  addEventListener("pagehide", save);
  return () => removeEventListener("pagehide", save);
}
/** After a reload: back to that place. The browser tries too, but before the conversation is drawn, while the page is short. */
export function restorePlace() {
  try {
    const y = Number(sessionStorage.getItem(PLACE)), [nav] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
    sessionStorage.removeItem(PLACE); // once: this also runs when the visitor comes back from another page of the site
    if (y && nav?.type === "reload" && !touched) scrollTo({ top: y, behavior: "instant" });
  } catch {}
}

let lit: Animation | null = null; // one glow at a time: the newest result's
/** Two soft pulses, or one steady highlight that fades when the visitor asked for less motion. */
function glow(el: HTMLElement) {
  const ring = (a: number, b: number) => ({ boxShadow: `0 0 0 ${a}px color-mix(in srgb, var(--stub) ${b}%, transparent)` });
  const still = calm();
  lit?.cancel();
  lit = el.animate(still ? [ring(5, 95), { ...ring(5, 95), offset: 0.7 }, ring(5, 0)] : [ring(0, 0), { ...ring(6, 95), offset: 0.35 }, ring(0, 0)],
    { id: "glow", duration: still ? 2000 : 1000, iterations: still ? 1 : 2, easing: "ease-in-out" });
}
