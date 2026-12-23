import { test as plain, type Page } from "@playwright/test";

/** A stand-in for Cloudflare's script. `mode` can be "pass", "tick" (shows a box) or "fail". */
const script = `window.turnstile = {
  render(el, o) {
    const pass = () => o.callback("pass-" + Math.random());
    const mode = window.robotMode || "pass";
    if (mode === "pass") setTimeout(pass, 50);
    else if (mode === "fail") setTimeout(() => o["error-callback"]("300030"), 50);
    else {
      o["before-interactive-callback"]();
      const b = document.createElement("button");
      b.textContent = "I am human";
      b.onclick = () => { o["after-interactive-callback"](); pass(); };
      el.appendChild(b);
    }
    return "w";
  },
  remove() {},
};`;
export const robot = (page: Page, mode: string) => page.addInitScript(`window.robotMode = ${JSON.stringify(mode)}`);
export const test = plain.extend({
  context: async ({ context }, ready) => {
    await context.route("https://challenges.cloudflare.com/**", (r) => r.fulfill({ contentType: "text/javascript", body: script }));
    await ready(context);
  },
});
