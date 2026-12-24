"use client";
import { FileText, Upload as UploadIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useViewer } from "@/components/viewer";
import { api, type Doc, type Upload } from "@/lib/api";
import { getDocuments, useSession } from "@/lib/session";
import { HEADLINE, MAX_FILE, NEWER_POLICY } from "@/lib/shop";

export function Documents() {
  const { ready, withSpace, ask, busy, notice } = useSession(), view = useViewer(), router = useRouter();
  const [docs, setDocs] = useState<Doc[] | null>(null), [working, setWorking] = useState<string | null>(null);
  const [done, setDone] = useState<Upload | null>(null), [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false), file = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => withSpace(getDocuments).then(setDocs, (e: Error) => setError(e.message)), [withSpace]);
  useEffect(() => { if (ready) void refresh(); }, [ready, refresh]);

  const send = async (name: string, fill: (f: FormData) => void | Promise<void>) => {
    if (working) return;
    setWorking(name); setDone(null); setError(null);
    try {
      const body = new FormData();
      await fill(body);
      setDone(await withSpace((s) => api<Upload>(`/sandboxes/${s.id}/documents`, { method: "POST", body })));
      await refresh();
    } catch (e) { setError((e as Error).message); } finally { setWorking(null); }
  };
  const sendFile = (f: File | undefined) => {
    if (!f) return;
    if (f.size > MAX_FILE) { setDone(null); setError("This file is over 4 MB. Please choose a smaller one."); return; }
    void send(f.name, (b) => b.set("file", f));
  };
  const sample = () => send("returns-policy-v3.pdf", async (b) => {
    const r = await fetch(NEWER_POLICY);
    if (!r.ok) throw new Error("The sample file didn't load. Please try again.");
    b.set("file", await r.blob(), "returns-policy-v3.pdf");
  });
  const policy = docs?.find((d) => d.title === "Returns Policy");
  return (
    <div className="narrow">
      <h1>Documents</h1>
      {notice && <p className="glass notice" role="status">{notice}</p>}
      <div className="glass card">
        <p>The bot answers only from these. Upload a new version of a document and the old one stops being used at once.</p>
        {policy?.version === 2 && <div className="offer">
          <p><b>Try it:</b> the shop has a newer returns policy. It gives 30 days for opened items instead of 14.</p>
          <button className="btn" disabled={!!working} onClick={sample}>Upload version 3</button>
        </div>}
      </div>
      <div aria-live="polite" className="status">
        {working && <p className="glass notice waiting"><i aria-hidden />Reading {working}…</p>}
        {done && <div className="glass notice good">
          <p><b>{done.replaced ? `Version ${done.version} replaces version ${done.replaced} of ${done.title}.` : `${done.title} was added.`}</b> The bot uses it from now on.</p>
          {done.title === "Returns Policy" && <button className="btn" disabled={busy} onClick={() => { void ask(HEADLINE); router.push("/"); }}>Ask about the 20-day return again</button>}
        </div>}
        {error && <p className="glass notice" role="alert">{error} {!docs && <button className="link" onClick={() => { setError(null); void refresh(); }}>Try again</button>}</p>}
      </div>
      <ul className="docs">
        {docs?.map((d) => (
          <li className="ticket" key={d.id}>
            <div className="glass body"><h2>{d.title}</h2><p>{d.source}</p></div>
            <div className="stub"><div><b>Version {d.version}</b><span>{d.pages ? `${d.pages} pages` : `${d.passages} sections`}</span>
              <button className="view" aria-label={`View document: ${d.title}`} onClick={() => view({ document_id: d.id, version: d.version, title: d.title })}><FileText aria-hidden />View document</button></div></div>
          </li>
        ))}
        {!docs && !error && <li className="glass notice">Loading the documents…</li>}
      </ul>
      <section className="glass card">
        <h2>Add your own</h2>
        <p><b>Don&apos;t upload anything private.</b> The free AI services behind this demo may keep what they receive. Only you can see your copy of the shop, and it closes after one hour.</p>
        <div className={over ? "drop over" : "drop"} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); sendFile(e.dataTransfer.files[0]); }}>
          <button className="btn" disabled={!!working} onClick={() => file.current?.click()}><UploadIcon aria-hidden />Choose a file</button>
          <span>or drop it here. PDF, Word or HTML, up to 4 MB and 60 pages.</span>
          <input ref={file} type="file" hidden accept=".pdf,.docx,.html,.htm" aria-label="File to upload"
            onChange={(e) => { sendFile(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
        <form className="contact" onSubmit={(e: FormEvent<HTMLFormElement>) => {
          e.preventDefault();
          const url = String(new FormData(e.currentTarget).get("url")).trim();
          if (url) void send("the web page", (b) => b.set("url", url));
        }}>
          <label htmlFor="url">Or add a public web page</label>
          <div className="row"><input id="url" name="url" type="url" required maxLength={2000} placeholder="https://" /><button className="btn" disabled={!!working}>Add page</button></div>
        </form>
      </section>
    </div>
  );
}
