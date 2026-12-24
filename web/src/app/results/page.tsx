import type { Metadata } from "next";
import results from "@/data/results.json";

export const metadata: Metadata = { title: "Results" };
const Head = ({ first, extra }: { first: string; extra: string }) => (
  <thead><tr><th scope="col">{first}</th><th scope="col" className="num">Correct</th><th scope="col" className="num">Backed by the source</th><th scope="col" className="num">Admits it doesn&apos;t know</th><th scope="col" className="num">{extra}</th></tr></thead>
);

export default function Page() {
  const h = results.headline;
  return (
    <div className="narrow wide">
      <h1>Correct answers went from {h.before}% to {h.after}%</h1>
      <div className="glass card">
        <p>The search and answer engine behind this bot was measured on WixQA, a public set of real customer questions with answers written by Wix support experts. Each fix was tested alone and kept only if it earned its place.</p>
        <p><b>These are practice results.</b> The fixes were tuned on these {h.questions} questions, so expect a lower score on new ones. The final test on 150 unseen questions hasn&apos;t been run yet.</p>
      </div>
      <section className="glass card">
        <h2>What each fix did</h2>
        <div className="scroll" tabIndex={0} role="region" aria-label="Results of each fix"><table>
          <Head first="Fix" extra="Kept?" />
          <tbody>{results.fixes.map((f) => <tr key={f.name} className={f.kept === false ? "dropped" : undefined}><th scope="row">{f.name}</th><td className="num">{f.correct}%</td><td className="num">{f.supported}%</td><td className="num">{f.declines}%</td><td className="num">{f.kept === null ? "" : f.kept ? "Yes" : "No"}</td></tr>)}</tbody>
        </table></div>
        <p>The gain of {h.after - h.before} points in correct answers is between {h.low} and {h.high} points with 95% confidence. The gain in backed-up answers is too small to be sure of with this few questions.</p>
      </section>
      <section className="glass card">
        <h2>What didn&apos;t help</h2>
        <ul>
          <li><b>The first citing instructions</b> made the AI refuse questions it had the right article for.</li>
          <li><b>Adding keyword search</b> made no clear difference.</li>
          <li><b>A second AI to re-sort the search results</b> gained a little on one question set, nothing clear on this one, and took 2 to 45 seconds per question.</li>
        </ul>
      </section>
      <section className="glass card">
        <h2>The two free models</h2>
        <div className="scroll" tabIndex={0} role="region" aria-label="Results of each model"><table>
          <Head first="Model" extra="Typical time" />
          <tbody>{results.models.map((m) => <tr key={m.name}><th scope="row">{m.name}</th><td className="num">{m.correct}%</td><td className="num">{m.supported}%</td><td className="num">{m.declines}%</td><td className="num">{m.seconds} s</td></tr>)}</tbody>
        </table></div>
        <p>With this few questions, none of the score differences between the two is certain.</p>
      </section>
      <section className="glass card">
        <h2>How it was graded</h2>
        <p>An AI judge (Claude Sonnet) compared each answer with the expert&apos;s answer and the sources, without knowing which version wrote it. It agreed with a stronger judge (Claude Opus) on 96% of correctness grades and 92% of source grades. No person has checked the grades yet.</p>
        <p>The &quot;admits it doesn&apos;t know&quot; column comes from 25 separate questions the help center can&apos;t answer. This bot adds a few rules for a shop that these scores don&apos;t cover.</p>
        <p className="small">Data: WixQA by Wix, MIT licence. <a href="/licences.txt">Licences for the icons and font</a></p>
      </section>
    </div>
  );
}
