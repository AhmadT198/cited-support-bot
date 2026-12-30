import AxeBuilder from "@axe-core/playwright";
import { expect, type Page } from "@playwright/test";
import { robot, test } from "./base";

const HEADLINE = "Can I return opened headphones after 20 days?";
const OWN = ["Can I wash the vacuum's filter?", "Is the water tank dishwasher safe?", "How do I get a return code?"];
/** On a phone the question box and the suggestions are behind a button in the pinned panel. */
const openOwn = async (page: Page) => {
  if (page.viewportSize()!.width > 560 || new URL(page.url()).pathname !== "/") return;
  await page.locator(".dock[data-ready]").waitFor();
  const b = page.getByRole("button", { name: "Ask my own question" });
  if (await b.isVisible()) await b.click();
};
const pick = async (page: Page, q: string) => { const b = page.getByRole("button", { name: q, exact: true }); if (q !== HEADLINE) await openOwn(page); await b.click(); };
const type = async (page: Page, q: string) => { await openOwn(page); await page.getByLabel("Your question").fill(q); await page.keyboard.press("Enter"); };
const openMenu = async (page: Page) => { const b = page.getByRole("button", { name: "Menu" }); if (await b.isVisible()) await b.click(); };
const ticket = (page: Page, q: string) => page.getByRole("article").filter({ has: page.getByRole("heading", { name: q }) }).last();

test("a newer policy changes the answer and its source", async ({ page }) => {
  await page.goto("/");
  await pick(page, HEADLINE);
  const first = ticket(page, HEADLINE);
  await expect(first).toContainText("past the 14-day limit");
  await expect(first.getByLabel("Source", { exact: true })).toContainText("Version 2, page 2");
  await first.getByRole("button", { name: /^View document/ }).click();
  const doc = page.getByRole("dialog");
  await expect(doc.locator("mark")).toContainText("within 14 days");
  await expect(doc.locator("mark")).toBeInViewport();
  await page.keyboard.press("Escape");
  await expect(doc).toBeHidden();

  await openMenu(page);
  await page.getByRole("link", { name: "Documents" }).click();
  await page.getByRole("button", { name: "Upload version 3" }).click();
  await expect(page.getByText("Version 3 replaces version 2 of Returns Policy.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Upload version 3" })).toBeHidden();
  await page.getByRole("button", { name: /Ask about the 20-day return/ }).click();
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("article")).toHaveCount(2);
  const second = page.getByRole("article").nth(1);
  await expect(second).toContainText("within the 30-day limit");
  await expect(second.getByLabel("Source", { exact: true })).toContainText("Version 3");
  // The old answer still opens the version it was based on, and says it was replaced
  await page.getByRole("article").first().getByRole("button", { name: /^Source 1/ }).click();
  await expect(doc).toContainText("replaced by version 3");
  await expect(doc.locator("mark")).toContainText("within 14 days");
  await page.keyboard.press("Escape");
  await page.reload();
  await expect(page.getByRole("article")).toHaveCount(2);
});

test("order: the wrong email gets nothing, the right one gets the status", async ({ page }) => {
  await page.goto("/");
  await type(page, "Where's my order #1042?");
  await expect(page.getByRole("article")).toContainText("Which email address");
  await type(page, "wrong@example.com");
  await expect(page.getByRole("article").nth(1)).toContainText("can't find an order");
  await type(page, "sam@example.com");
  await expect(page.getByRole("article").nth(2)).toContainText("Out for delivery");
  await expect(page.getByLabel("Order", { exact: true })).toContainText("Wireless headphones");
  expect(await page.evaluate(() => localStorage.getItem("cited-answers"))).not.toContain("sam@example.com");
});

test("a gap offers a person, shows what they get, and lands on the list", async ({ page }) => {
  const q = "Do you match prices from other shops?";
  await page.goto("/gaps");
  await expect(page.getByText("Nothing here yet")).toBeVisible();
  await pick(page, q);
  await ticket(page, q).getByRole("button", { name: "Talk to a person" }).click();
  await page.getByLabel(/How can a person reach you/).fill("visitor@example.com");
  await page.getByRole("button", { name: "Send conversation" }).click();
  await expect(ticket(page, q)).toContainText("nobody will write back");
  await expect(ticket(page, q)).toContainText("Contact: visitor@example.com");
  await openMenu(page);
  await page.getByRole("link", { name: "Docs gaps" }).click();
  await expect(page.getByRole("row", { name: q })).toContainText("1");
});

test("a saved answer says so, a live one doesn't", async ({ page }) => {
  await page.goto("/");
  await pick(page, HEADLINE); // the stand-in AI answers this one live
  await expect(ticket(page, HEADLINE)).toContainText("14-day limit");
  await expect(ticket(page, HEADLINE)).not.toContainText("Saved answer");
  await page.route("**/messages", async (r) => {
    const res = await r.fetch();
    await r.fulfill({ response: res, json: { ...(await res.json()), saved: true } });
  });
  await pick(page, "Do you ship to Germany?");
  await expect(ticket(page, "Do you ship to Germany?")).toContainText("Saved answer: the AI wrote it earlier");
});

test("problems are explained and can be retried", async ({ page }) => {
  await page.goto("/");
  await pick(page, "My robot vacuum is blinking red"); // the stand-in AI fails here
  await expect(page.getByRole("article")).toContainText("AI service isn't responding");
  await expect(page.getByRole("button", { name: "Try again" })).toBeVisible();
  await page.route("**/api/conversations/**", (r) => r.abort());
  await pick(page, "Do you ship to Germany?");
  const t = ticket(page, "Do you ship to Germany?");
  await expect(t).toContainText("can't be reached");
  await page.unroute("**/api/conversations/**");
  await t.getByRole("button", { name: "Try again" }).click();
  await expect(t).toContainText("£14.95");
  await type(page, "Can I bring my dog?"); // no saved vector for this one
  const typed = ticket(page, "Can I bring my dog?");
  await expect(typed).toContainText("only knows the prepared questions");
  await expect(typed.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await page.goto("/documents");
  await page.getByLabel("File to upload").setInputFiles({ name: "notes.pdf", mimeType: "application/pdf", buffer: Buffer.from("not a pdf") });
  await expect(page.getByRole("alert").filter({ hasText: "PDF" })).toBeVisible();
});

test("an ended space is replaced, and the visitor is told", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("cited-answers", JSON.stringify({ turns: [],
    space: { id: crypto.randomUUID(), conversation_id: crypto.randomUUID(), expires_at: "2020-01-01T00:00:00Z" } })));
  await page.goto("/");
  await pick(page, HEADLINE);
  await expect(page.getByText("one-hour demo space ended")).toBeVisible();
  await expect(ticket(page, HEADLINE)).toContainText("14-day limit");
});

test("the bubble works inside a page, and only the bubble can be framed", async ({ page, request }) => {
  await page.goto("/website");
  await page.getByRole("button", { name: "Ask us" }).click();
  const chat = page.frameLocator('iframe[title="Support chat"]');
  await chat.getByRole("button", { name: "Do you ship to Germany?" }).click();
  await expect(chat.getByRole("article")).toContainText("£14.95");
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.locator("iframe")).toBeHidden();
  expect((await request.get("/")).headers()["content-security-policy"]).toBe("frame-ancestors 'none'");
  expect((await request.get("/documents")).headers()["content-security-policy"]).toBe("frame-ancestors 'none'");
  expect((await request.get("/bubble")).headers()["content-security-policy"]).toBeUndefined();
});

for (const scheme of ["light", "dark"] as const)
  test(`every page fits and is accessible, ${scheme}`, async ({ page }, info) => {
    await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce" });
    const problems: string[] = [];
    page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
    for (const path of ["/", "/documents", "/gaps", "/results", "/website"]) {
      await page.goto(path);
      if (path === "/") { await pick(page, HEADLINE); await expect(page.getByRole("article")).toContainText("14-day"); }
      if (path === "/documents") await expect(page.getByText("robot-vacuum-manual.pdf")).toBeVisible();
      if (path === "/gaps") await expect(page.getByText("Nothing here yet")).toBeVisible();
      const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      expect(wide, `${path} scrolls sideways`).toBeLessThanOrEqual(0);
      const { violations } = await new AxeBuilder({ page }).analyze();
      expect(violations.map((v) => `${path} ${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${info.project.name}-${scheme}${path.replace("/", "-")}.png`, fullPage: true });
    }
    expect(problems).toEqual([]);
  });

test("the Telegram button takes the visitor's own copy along", async ({ page }) => {
  await page.goto("/");
  const link = page.getByRole("link", { name: "Open in Telegram" });
  await expect(link).toHaveAttribute("href", "https://t.me/example_bot");
  await page.route("https://t.me/**", (r) => r.fulfill({ body: "telegram" }));
  await pick(page, "Do you ship to Germany?");
  await expect(ticket(page, "Do you ship to Germany?").getByRole("button", { name: /View document/ })).toBeVisible();
  await link.click();
  await expect(page).toHaveURL(/^https:\/\/t\.me\/example_bot\?start=[0-9a-f-]{36}$/);
});

test("the robot check: tick the box, then the answer comes", async ({ page }) => {
  await robot(page, "tick");
  await page.goto("/");
  await pick(page, "Do you ship to Germany?");
  await expect(page.getByText("please tick the box")).toBeVisible();
  const box = page.getByRole("button", { name: "I am human" });
  await expect(box).toBeInViewport();
  await box.click();
  await expect(ticket(page, "Do you ship to Germany?")).toContainText("5 to 8 working days");
  await expect(page.getByText("please tick the box")).toBeHidden();
});

test("the robot check fails, and trying again works", async ({ page }) => {
  await robot(page, "fail");
  await page.goto("/");
  await pick(page, "Do you ship to Germany?");
  const t = ticket(page, "Do you ship to Germany?");
  await expect(t.getByRole("alert")).toContainText("robot check didn't finish");
  await page.evaluate("window.robotMode = 'pass'");
  await t.getByRole("button", { name: "Try again" }).click();
  await expect(t).toContainText("5 to 8 working days");
});

test("one check covers the whole visit", async ({ page }) => {
  let spaces = 0;
  page.on("request", (r) => { if (r.url().endsWith("/api/sandboxes")) spaces++; });
  await page.goto("/");
  await pick(page, "Do you ship to Germany?");
  await expect(ticket(page, "Do you ship to Germany?")).toContainText("working days");
  await robot(page, "fail"); // from the next page on, a second check would fail
  await page.goto("/documents");
  await expect(page.getByRole("heading", { name: "Returns Policy" })).toBeVisible();
  expect(spaces).toBe(1);
});

test("a visitor can't pretend to be someone else, and a big file gets through", async ({ request }) => {
  const forged = { "x-site-secret": "made-up", "x-visitor": "9.9.9.9" }; // the site replaces both
  const space = await request.post("/api/sandboxes", { headers: forged, data: { robot_check: `pass-${Math.random()}` } });
  expect(space.status()).toBe(201);
  expect((await request.post("http://127.0.0.1:8020/sandboxes", { headers: forged })).status()).toBe(403);
  const html = `<h1>Big</h1><p>One lamp.</p><!--${"x".repeat(3_900_000)}-->`;
  const up = await request.post(`/api/sandboxes/${(await space.json()).id}/documents`, { multipart: { file: { name: "big.html", mimeType: "text/html", buffer: Buffer.from(html) } } });
  expect([201, 501]).toContain(up.status()); // 501: read in full, but this copy has no search model
});

test("custom questions are counted, and starting over doesn't bring them back", async ({ page }, info) => {
  await page.goto("/");
  await pick(page, "Do you ship to Germany?");
  const left = page.getByText(/custom questions? left today/);
  await expect(left).toHaveText("3 custom questions left today"); // a prepared question is free
  for (const [i, q] of OWN.entries()) {
    if (i === 2) await page.getByRole("button", { name: "Start over" }).click();
    await type(page, q);
    await expect(ticket(page, q)).toContainText("couldn't find this");
    await expect(left).toHaveText(`${2 - i} custom question${i === 1 ? "" : "s"} left today`);
  }
  await type(page, "Can I descale the coffee machine with vinegar?");
  await expect(page.getByRole("article").last()).toContainText("used your 3 custom questions for today");
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${info.project.name}-custom.png` });
  await type(page, "Where's my order #1042?");
  await expect(page.getByRole("article").last()).toContainText("Which email address");
});

test("on a phone the links open from one button, and the first step is on the first screen", async ({ page }, info) => {
  test.skip(info.project.name !== "phone", "the links always show on wider screens");
  await page.setViewportSize({ width: 390, height: 664 });
  await page.goto("/");
  const links = page.getByRole("navigation", { name: "Main" }), menu = page.getByRole("button", { name: "Menu" });
  await expect(page.locator("[data-guide]").getByRole("button")).toBeInViewport({ ratio: 1 });
  await expect(links).toBeHidden();
  await menu.tap();
  await expect(links.getByRole("link")).toHaveCount(5);
  await page.keyboard.press("Escape");
  await expect(links).toBeHidden();
  await menu.tap();
  await links.getByRole("link", { name: "Results" }).tap();
  await expect(page).toHaveURL(/results/);
  await expect(links).toBeHidden();
});

test("a source number stays on the line of the word before it", async ({ page }) => {
  await page.goto("/");
  await page.locator("[data-guide]").getByRole("button").click();
  const mark = page.locator(".mark").first();
  await expect(mark).toContainText("limit");
  expect(await mark.evaluate((e) => e.getClientRects().length)).toBe(1);
});
