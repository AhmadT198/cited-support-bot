import { expect } from "@playwright/test";
import { test } from "./base";
test.skip(!process.env.SHOTS, "only for looking at the design");
test("states", async ({ page }, info) => {
  const shot = (n: string) => page.screenshot({ path: `${process.env.SHOTS}/${info.project.name}-state-${n}.png` });
  await page.goto("/"); await expect(page.locator("[data-guide]")).toBeVisible(); await shot("first");
  if (info.project.name === "phone") await page.getByRole("button", { name: "Ask my own question" }).click();
  await page.getByLabel("Your question").fill("Do you match prices from other shops?"); await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Talk to a person" }).click();
  await page.getByRole("button", { name: "Send conversation" }).click();
  await expect(page.getByText("nobody will write back")).toBeVisible(); await page.waitForTimeout(700); await shot("person");
  await page.getByRole("button", { name: "Can I return opened headphones after 20 days?" }).click();
  await page.getByRole("button", { name: /^View document/ }).click();
  await expect(page.locator("mark")).toBeVisible(); await page.waitForTimeout(300); await shot("viewer");
  await page.goto("/website"); await page.getByRole("button", { name: "Ask us" }).click();
  const f = page.frameLocator("iframe"); await f.getByRole("button", { name: "Do you ship to Germany?" }).click();
  await expect(f.getByText("£14.95")).toBeVisible(); await page.waitForTimeout(700); await shot("bubble");
});
