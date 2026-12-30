import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import results from "../data/results.json";
import { SUGGESTIONS } from "./shop";
import { blocks, lastWord, maskEmails, place, spans } from "./text";

const read = (p: string) => readFileSync(new URL(`../../../${p}`, import.meta.url));

describe("answers", () => {
  it("turns [1] into marks and keeps the rest as text", () => {
    expect(spans("Yes [1][2]. <b>x</b> **now**")).toEqual([
      { text: "Yes" }, { cite: 1, after: "" }, { cite: 2, after: "." }, { text: " <b>x</b> " }, { text: "now", bold: true }]);
  });
  it("groups list lines", () => {
    expect(blocks("Do this:\n1. Dry it [1].\n2. Wait.\n\nThen go.").map((b) => b.kind)).toEqual(["p", "ol", "p"]);
    expect(blocks("20 days is fine. 14 is not.")).toHaveLength(1);
  });
  it("hides email addresses before saving", () => expect(maskEmails("it's sam.b@example.co.uk ok")).toBe("it's s***@example.co.uk ok"));
  it("names pages", () => {
    expect(place({ page: 2, last_page: 3 })).toBe("pages 2 to 3");
    expect(place({ page: null, last_page: null })).toBeNull();
  });
});

describe("copies stay the same as their originals", () => {
  it("suggested questions", () => {
    const demo = read("api/src/bot/demo.py").toString();
    for (const s of SUGGESTIONS) expect(demo).toContain(`"${s}"`);
  });
  it("sample policy", () => expect(read("web/public/demo/returns-policy-v3.pdf").equals(read("demo/files/returns-policy-v3.pdf"))).toBe(true));
  it("the results count the saved answers", () => {
    type Saved = { question: string; right: boolean };
    const saved = (f: string) => JSON.parse(read(`demo/results/${f}.json`).toString()) as Saved[];
    for (const r of results.shop) {
      const rows = r.files.flatMap(saved);
      expect([r.right, r.of]).toEqual([rows.filter((q) => q.right).length, rows.length]);
      const missed = results.misses.filter((m) => m.who === "main").map((m) => m.question);
      for (const q of rows) if (!q.right) expect(missed).toContain(q.question);
    }
  });
  it("the manuals test has a score only when all 210 questions are graded", () => {
    type Answer = { grade?: string; person?: string };
    type Row = { category: string; bot: Answer; plain: Answer };
    const manuals = results.manuals as null | Record<"bot" | "plain", { correct: number; refused: number; wrong: number }>;
    if (!manuals) return; // the answers are published together with their grades
    const rows = JSON.parse(read("demo/results/manuals.json").toString()) as Row[];
    expect(rows).toHaveLength(210);
    for (const who of ["bot", "plain"] as const) {
      const count = (grade: string, unanswerable: boolean[]) => rows.filter((r) => unanswerable.includes(r.category === "Unanswerable") && (r[who].person ?? r[who].grade) === grade).length;
      expect(manuals[who]).toMatchObject({ correct: count("correct", [false]), refused: count("correct", [true]), wrong: count("wrong", [true, false]) });
    }
  });
});

it("finds the word that stays with a source number", () => {
  expect(["the 14-day limit", "limit", "ends here ", "", "see https://example.com/a/very/long/address"].map(lastWord)).toEqual(["limit", "limit", "here ", "", ""]);
});
