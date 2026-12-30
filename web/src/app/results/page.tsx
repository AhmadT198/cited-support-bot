import type { Metadata } from "next";
import data from "@/data/results.json";

export const metadata: Metadata = { title: "Results" };

type Counts = { answerable: number; unanswerable: number; correct: number; incomplete: number; no_answer: number; refused: number; wrong: number };
type Results = {
  shop: { name: string; files: string[]; right: number; of: number }[];
  misses: { question: string; note: string; who: string }[];
  manuals: { people: number; differed: number; doubted: number; bot: Counts; plain: Counts } | null;
};
const { shop, misses, manuals } = data as Results;
const REPO = "https://github.com/AhmadT198/cited-support-bot/blob/main";
const all = shop.reduce((n, r) => n + r.of, 0);

function Manuals({ m }: { m: NonNullable<Results["manuals"]> }) {
  const total = m.bot.answerable + m.bot.unanswerable;
  const rows: [string, number, number, number][] = [
    ["Correct answers", m.bot.correct, m.plain.correct, m.bot.answerable],
    ["Says so when the manual has no answer", m.bot.refused, m.plain.refused, m.bot.unanswerable],
    ["Wrong answers given as fact", m.bot.wrong, m.plain.wrong, total],
    ["Incomplete answers", m.bot.incomplete, m.plain.incomplete, m.bot.answerable],
    ["No answer, although the manual has one", m.bot.no_answer, m.plain.no_answer, m.bot.answerable],
  ];
  return <>
    <table>
      <thead><tr><th scope="col">{total} questions</th><th scope="col" className="num">This bot</th><th scope="col" className="num">Plain Gemini</th><th scope="col" className="num">Out of</th></tr></thead>
      <tbody>{rows.map(([name, bot, plain, of]) => <tr key={name}><th scope="row">{name}</th><td className="num"><b>{bot}</b></td><td className="num">{plain}</td><td className="num">{of}</td></tr>)}</tbody>
    </table>
    <p>Both use the same AI model. Plain Gemini reads the whole manual each time. The bot searches it, sends a few passages and shows its source.</p>
    <p>An AI (Claude) graded the answers without knowing which system wrote them. {m.people
      ? `A person graded ${m.people} of them again and disagreed on ${m.differed}. Where they differed, the person's grade counts.`
      : "No person has checked the grades yet."}</p>
  </>;
}

export default function Page() {
  return (
    <div className="narrow wide">
      <h1>How well it answers</h1>
      <section className="glass card">
        <h2>Test on six real manuals</h2>
        {manuals ? <Manuals m={manuals} /> : <p>210 questions about two ovens, a vacuum cleaner, a home cinema, a games console and a blood pressure monitor. <b>This test isn&apos;t finished, so there is no score yet.</b></p>}
        <p>The questions come from <a href="https://zenodo.org/records/17410809">TechManualQA-700</a>, a public set from October 2025 (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>). Its questions were written by an AI and only partly checked by people. The <a href={`${REPO}/demo/manuals/RULES.md`}>rules</a> were written before the test.</p>
      </section>
      <section className="glass card">
        <h2>Checks on the demo shop</h2>
        <table>
          <thead><tr><th scope="col">Questions</th><th scope="col" className="num">Right</th></tr></thead>
          <tbody>{shop.map((r) => <tr key={r.name}><th scope="row">{r.name}</th><td className="num" style={{ whiteSpace: "nowrap" }}>{r.right} of {r.of}</td></tr>)}</tbody>
        </table>
        <p>These {all} questions were used to improve the bot, so they show that it works as intended, not how it does on new questions. An AI (Claude) wrote them and read every answer.</p>
      </section>
      <section className="glass card">
        <h2>What went wrong in the shop checks</h2>
        <ul>{misses.map((m) => <li key={m.who + m.question}><b>&quot;{m.question}&quot;</b>{m.who !== "main" && ` (${m.who})`} {m.note}</li>)}</ul>
        <p>The bot asks Gemini first, then Gemma, then Nemotron. &quot;Alone&quot; means that only this backup model was asked.</p>
      </section>
      <p className="small"><a href="/licences.txt">Licences for the icons and font</a></p>
    </div>
  );
}
