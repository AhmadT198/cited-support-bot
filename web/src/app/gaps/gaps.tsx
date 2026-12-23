"use client";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Gap } from "@/lib/api";
import { useSession } from "@/lib/session";
import { SUGGESTIONS } from "@/lib/shop";

export function Gaps() {
  const { ready, withSpace, ask, busy } = useSession(), router = useRouter();
  const [gaps, setGaps] = useState<Gap[] | null>(null), [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (ready) withSpace((s) => api<Gap[]>(`/sandboxes/${s.id}/gaps`)).then(setGaps, (e: Error) => setError(e.message));
  }, [ready, withSpace]);
  const example = SUGGESTIONS[3]!;
  return (
    <div className="narrow">
      <h1>Docs gaps</h1>
      <div className="glass card">
        <p>Questions the documents couldn&apos;t answer. A shop owner reads this list to see what to write next.</p>
        {error && <p role="alert">{error}</p>}
        {!gaps && !error && <p>Loading the list…</p>}
        {gaps?.length === 0 && <div className="offer"><p>Nothing here yet. Ask something the shop&apos;s documents don&apos;t cover:</p>
          <button className="btn" disabled={busy} onClick={() => { void ask(example); router.push("/"); }}>{example}</button></div>}
        {!!gaps?.length && <table><thead><tr><th scope="col">Question</th><th scope="col" className="num">Times asked</th></tr></thead>
          <tbody>{gaps.map((g) => <tr key={g.question}><td>{g.question}</td><td className="num">{g.times}</td></tr>)}</tbody></table>}
      </div>
    </div>
  );
}
