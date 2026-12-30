import Link from "next/link";
import { Chat } from "@/components/chat";
import { TelegramButton } from "@/components/telegram";

export default function Page() {
  return (
    <div className="home">
      <section className="intro">
        <h1>Support bot with a source on every answer</h1>
        <div className="glass card">
          <p>It answers from the documents and orders of an invented electronics shop, shows its source, and hands over to a person when it isn&apos;t sure. Six short steps show you how.</p>
          <p className="row"><Link className="btn quiet" href="/results">See the results</Link><TelegramButton /></p>
        </div>
      </section>
      <Chat guided />
    </div>
  );
}
