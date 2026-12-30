import { expect, type Page } from "@playwright/test";
import { test } from "./base";

// The guided demo, as a visitor meets it: press what the panel offers, and never scroll.
const HEADLINE = "Can I return opened headphones after 20 days?";
const SIZES = [[1440, 900], [1280, 640], [390, 780]] as const;
const guide = (page: Page) => page.locator("[data-guide]");
const at = (page: Page, step: string) => expect(guide(page)).toHaveAttribute("data-guide", step);
/** Until the page hasn't moved for 300 ms. */
const still = (page: Page) => page.evaluate(() => new Promise<void>((ok) => {
  let y = scrollY, since = performance.now();
  const f = (now: number) => { if (scrollY !== y) { y = scrollY; since = now; } if (now - since > 300) ok(); else requestAnimationFrame(f); }; requestAnimationFrame(f);
}));
/** With the mouse, where the button is on the screen now. Playwright's own click may scroll the page first, which would hide a button that is out of view. */
async function press(page: Page, name: string | RegExp) {
  const b = guide(page).getByRole("button", { name });
  await expect(b).toBeEnabled();
  await still(page);
  await expect(b).toBeInViewport({ ratio: 1 });
  const r = (await b.boundingBox())!;
  await page.mouse.click(r.x + r.width / 2, r.y + r.height / 2);
}

type Frame = { t: number; y: number; at: string };
/** Writes down the scroll position in every frame. */
const record = (page: Page) => page.evaluate(() => {
  const log: { t: number; y: number; at: string }[] = []; (window as unknown as { log: typeof log }).log = log;
  const f = (t: number) => { log.push({ t, y: scrollY, at: document.querySelector<HTMLElement>("[data-guide]")?.dataset.guide ?? "" }); requestAnimationFrame(f); }; requestAnimationFrame(f);
});
const frames = (page: Page) => page.evaluate(() => (window as unknown as { log: Frame[] }).log);
/** Where the page moved more than 60 px between two frames, for the error message. */
const jumps = (log: Frame[]) => log.flatMap((f, i) => (i && Math.abs(f.y - log[i - 1]!.y) > 60 ? [`${f.at}: ${Math.round(log[i - 1]!.y)} to ${Math.round(f.y)} in ${Math.round(f.t - log[i - 1]!.t)} ms`] : [])).join("; ");
/** Fastest move, in px per second, over about 100 ms. A jump shows as many thousands. */
const topSpeed = (log: Frame[]) => {
  let max = 0, i = 0;
  for (const f of log) { while (f.t - log[i]!.t > 100) i++; if (f.t - log[i]!.t > 50) max = Math.max(max, Math.abs(f.y - log[i]!.y) / (f.t - log[i]!.t) * 1000); }
  return max;
};
/** Once the page has come to rest: the panel's buttons are in the window, whole and not covered. */
async function ready(page: Page, step: string) {
  await at(page, step);
  await still(page);
  for (const b of await guide(page).locator(".btn").all()) {
    await expect(b).toBeInViewport({ ratio: 1 });
    expect(await b.evaluate((e) => { const r = e.getBoundingClientRect(), top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2); return e.contains(top); }), `${step}: covered`).toBe(true);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
  // On a phone the step is pinned to the bottom: the newest result must end above it, or start at the top if it is too tall
  if (page.viewportSize()!.width <= 560) {
    const [top, end, dock] = await page.evaluate(() => {
      const newest = [...document.querySelectorAll("[data-key]")].at(-1)!, r = (newest.querySelector("[data-handoff]") ?? newest).getBoundingClientRect();
      return [r.top, r.bottom, document.querySelector("[data-dock]")!.getBoundingClientRect().top] as const;
    });
    expect(end <= dock || Math.abs(top - 20) < 3, `${step}: the result (${top} to ${end}) is behind the panel (${dock})`).toBe(true);
  }
}
const shot = async (page: Page, name: string) => { if (process.env.SHOTS) { await page.waitForTimeout(2100); await page.screenshot({ path: `${process.env.SHOTS}/demo-${name}.png` }); } };

async function walk(page: Page, tag: string) {
  const look = async (step: string, name = step) => { await ready(page, step); await shot(page, `${tag}-${name}`); };
  await at(page, "ask");
  await press(page, HEADLINE);
  await look("source");
  await expect(page.getByRole("article").last()).toContainText("past the 14-day limit");
  await expect(page.getByRole("article").last()).toBeInViewport({ ratio: 1 });
  await press(page, "View the returns policy");
  await expect(page.locator("mark")).toBeInViewport();
  await page.getByRole("button", { name: "Close document" }).click();
  await look("upload");
  await press(page, "Upload version 3");
  await look("again");
  await expect(page.getByText("Version 3 replaces version 2 of the Returns Policy.")).toBeInViewport({ ratio: 1 });
  await press(page, HEADLINE);
  await look("order");
  await expect(page.getByRole("article").last()).toContainText("within the 30-day limit");
  await expect(page.getByRole("article").last()).toBeInViewport({ ratio: 1 });
  await press(page, "Where's my order #1042?");
  await expect(guide(page).getByRole("button", { name: "sam@example.com" })).toBeVisible();
  await look("order", "email");
  await press(page, "sam@example.com");
  await look("person");
  await expect(page.getByRole("article").last()).toContainText("Out for delivery");
  await press(page, "Do you match prices from other shops?");
  await expect(guide(page).getByRole("button", { name: "Pass it to a person" })).toBeVisible();
  await look("person", "handover");
  await press(page, "Pass it to a person");
  await look("end");
  await expect(page.getByText("What the agent sees")).toBeInViewport();
}

for (const [width, height] of SIZES) for (const motion of ["no-preference", "reduce"] as const)
  test(`the whole demo without scrolling once, ${width}x${height}, motion ${motion}`, async ({ page }, info) => {
    test.skip(info.project.name !== "desktop", "sets its own sizes");
    test.setTimeout(90_000);
    await page.emulateMedia({ reducedMotion: motion, colorScheme: width === 1280 ? "dark" : "light" });
    await page.setViewportSize({ width, height });
    await page.goto("/");
    await at(page, "ask");
    // On a phone the first button is under the introduction: the visitor scrolls to it, as on any page
    await guide(page).getByRole("button").first().scrollIntoViewIfNeeded();
    await record(page);
    await walk(page, `${width}-${motion === "reduce" ? "still" : "moving"}`);
    if (motion === "no-preference") { const log = await frames(page); expect(topSpeed(log), jumps(log)).toBeLessThan(2000); }
    const glows = await page.evaluate(() => document.getAnimations().filter((a) => a.id === "glow").length);
    expect(glows).toBeLessThanOrEqual(1);
    await guide(page).getByRole("button", { name: "Start over" }).click();
    await at(page, "ask");
    await expect(page.getByRole("article")).toHaveCount(0);
  });

test("a reload keeps the place in the demo and doesn't move the page", async ({ page }) => {
  await page.goto("/");
  await guide(page).getByRole("button").first().scrollIntoViewIfNeeded(); // on a phone it is under the introduction
  await press(page, HEADLINE);
  await ready(page, "source");
  await press(page, "View the returns policy");
  await expect(page.locator("mark")).toBeVisible();
  await page.keyboard.press("Escape");
  await press(page, "Upload version 3");
  await ready(page, "again");
  const before = await page.evaluate(() => scrollY);
  await page.reload();
  await at(page, "again");
  await record(page);
  await page.waitForTimeout(800);
  const after = (await frames(page)).map((f) => f.y);
  expect([Math.min(...after), Math.max(...after)]).toEqual([before, before]);
  await expect(page.getByText("Version 3 replaces version 2")).toHaveCount(1);
  await guide(page).getByRole("button").first().scrollIntoViewIfNeeded();
  await press(page, HEADLINE);
  await ready(page, "order");
});

test("a visitor who scrolls during a move keeps the page", async ({ page }, info) => {
  test.skip(info.project.name !== "desktop", "uses a mouse wheel");
  await page.setViewportSize({ width: 1280, height: 500 });
  await page.goto("/");
  await guide(page).getByRole("button").first().scrollIntoViewIfNeeded(); // on a phone it is under the introduction
  await press(page, HEADLINE);
  await ready(page, "source");
  await press(page, "View the returns policy");
  await expect(page.locator("mark")).toBeVisible();
  await page.keyboard.press("Escape");
  await press(page, "Upload version 3");
  await ready(page, "again");
  const start = await page.evaluate(() => scrollY);
  await press(page, HEADLINE);
  await page.waitForFunction((y) => scrollY > y + 30, start, { polling: "raf" });
  await record(page);
  await page.mouse.wheel(0, -2000);
  await page.waitForTimeout(1200);
  // Their own scroll goes up, smoothly. The page must not add a move down, also not when the answer arrives.
  const y = (await frames(page)).map((f) => f.y), top = y.indexOf(Math.min(...y));
  expect(Math.max(...y.slice(top)) - y[top]!, y.join(" ")).toBeLessThan(5);
  expect(y[top]).toBeLessThan(start);
});

test("a question of their own in the middle doesn't lose the thread", async ({ page }) => {
  await page.goto("/");
  await guide(page).getByRole("button").first().scrollIntoViewIfNeeded(); // on a phone it is under the introduction
  await press(page, HEADLINE);
  await ready(page, "source");
  const phone = page.viewportSize()!.width <= 560;
  if (phone) { await page.getByRole("button", { name: "Ask my own question" }).tap(); await expect(page.getByLabel("Your question")).toBeFocused(); }
  await page.getByLabel("Your question").fill("Do you ship to Germany?");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("article").last()).toContainText("£14.95");
  await ready(page, "source");
  if (!phone) await expect(page.getByLabel("Your question")).toBeFocused();
  await press(page, "View the returns policy");
  await expect(page.locator("mark")).toContainText("within 14 days");
});

test("an upload that fails says so, and can be tried again or skipped", async ({ page }) => {
  await page.goto("/");
  await guide(page).getByRole("button").first().scrollIntoViewIfNeeded(); // on a phone it is under the introduction
  await press(page, HEADLINE);
  await ready(page, "source");
  await press(page, "View the returns policy");
  await expect(page.locator("mark")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.route("**/documents", (r) => r.fulfill({ status: 503, json: { error: "The document wasn't added." } }));
  await press(page, "Upload version 3");
  await expect(guide(page).getByRole("alert")).toHaveText("The document wasn't added.");
  await at(page, "upload"); // not marked as done
  await page.unroute("**/documents");
  await press(page, "Upload version 3");
  await ready(page, "again");
});

test("a person can't be reached: the demo says so and still ends", async ({ page }) => {
  await page.addInitScript(() => { if (!localStorage.getItem("cited-answers")) localStorage.setItem("cited-answers", JSON.stringify({ space: null, turns: [], demo: { skipped: ["ask", "source", "upload", "again", "order"] } })); });
  await page.goto("/");
  await at(page, "person");
  await guide(page).getByRole("button").first().scrollIntoViewIfNeeded();
  await press(page, "Do you match prices from other shops?");
  await expect(guide(page).getByRole("button", { name: "Pass it to a person" })).toBeVisible();
  await page.route("**/handoff", (r) => r.fulfill({ status: 429, json: { error: "Too many requests for now." } }));
  await press(page, "Pass it to a person");
  await at(page, "end");
  await expect(guide(page)).toContainText("wasn't sent, because the demo's limit is reached");
});
