import Link from "next/link";
import { Chat } from "@/components/chat";
import { TELEGRAM } from "@/lib/shop";
import results from "@/data/results.json";

export default function Page() {
  const { before, after, questions } = results.headline;
  return (
    <div className="home">
      <section className="intro">
        <h1>Support bot with a source on every answer</h1>
        <div className="glass card">
          <p>It answers from 4 documents of an invented camping shop. If they don&apos;t cover your question, it says so and offers a person.</p>
          <p className="score"><b>{before}% → {after}%</b> correct after {results.kept} fixes, on {questions} practice questions from real Wix customers.</p>
          <p className="row"><Link className="btn" href="/results">See the results</Link>{TELEGRAM && <a className="btn quiet" href={TELEGRAM}>Open in Telegram</a>}</p>
        </div>
      </section>
      <Chat />
    </div>
  );
}
