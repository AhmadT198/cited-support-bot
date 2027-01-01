import type { Metadata } from "next";
import Script from "next/script";

export const metadata: Metadata = { title: "Add to a website" };
const SITE = process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3010";

export default function Page() {
  return (
    <div className="narrow">
      <h1>Add the bot to a website</h1>
      <div className="glass card">
        <p>One line puts a chat button in the corner of any website. It&apos;s running on this page: press <b>Ask us</b>, bottom right.</p>
        <pre tabIndex={0} aria-label="Code to copy"><code>{`<script src="${SITE}/bubble.js" defer></script>`}</code></pre>
        <p>The chat opens inside its own frame, so it can&apos;t read or change the page around it.</p>
      </div>
      <p className="small"><a href="/licences.txt">Licences for the icons and font</a></p>
      <Script src="/bubble.js" />
    </div>
  );
}
