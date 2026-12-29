import Link from "next/link";
import { Chat } from "@/components/chat";
import { TelegramButton } from "@/components/telegram";

export default function Page() {
  return (
    <div className="home">
      <section className="intro">
        <h1>Support bot with a source on every answer</h1>
        <div className="glass card">
          <p>It answers from 4 documents of an invented camping shop. If they don&apos;t cover your question, it says so and offers a person.</p>
          <p className="row"><Link className="btn" href="/results">See the results</Link><TelegramButton /></p>
        </div>
      </section>
      <Chat />
    </div>
  );
}
