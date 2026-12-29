import type { Metadata } from "next";
import results from "@/data/results.json";

export const metadata: Metadata = { title: "Results" };

export default function Page() {
  return (
    <div className="narrow wide">
      <h1>How well it answers</h1>
      <div className="glass card">
        <p><b>These are early practice scores.</b> An AI (Claude) wrote the questions and graded the answers. No person has checked them yet, and each question was asked once.</p>
        <p>A larger test on new questions is being prepared. A person will check a sample of its grades.</p>
      </div>
      <section className="glass card">
        <h2>Questions about the demo shop</h2>
        <table>
          <thead><tr><th scope="col">Questions</th><th scope="col" className="num">Right</th></tr></thead>
          <tbody>{results.rows.map((r) => <tr key={r.name}><th scope="row">{r.name}</th><td className="num" style={{ whiteSpace: "nowrap" }}>{r.right} of {r.of}</td></tr>)}</tbody>
        </table>
        <p>The practice questions were used to improve the bot, so the new ones are the fairer test. There are only 19 of them, so the score could be quite different on a larger set.</p>
      </section>
      <section className="glass card">
        <h2>What it got wrong</h2>
        <ul>
          <li><b>&quot;I opened a sleeping mat 33 days ago. Is it too late to return it?&quot;</b> It gave the right reason, that 33 days is over the 30-day limit, followed by a confusing &quot;No.&quot;</li>
          <li><b>&quot;The courier left my parcel at the pick-up point 9 days ago. Can I still collect it?&quot;</b> It offered a person, although the documents have the answer.</li>
          <li><b>&quot;My tent arrived with a broken pole. What now?&quot;</b> It offered a person, although the documents have the answer.</li>
        </ul>
      </section>
      <p className="small"><a href="/licences.txt">Licences for the icons and font</a></p>
    </div>
  );
}
