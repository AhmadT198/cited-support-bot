"use client";
import { FileText, Upload as UploadIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useViewer } from "@/components/viewer";
import type { Doc, Upload } from "@/lib/api";
import { getDocuments, useSession } from "@/lib/session";
import { HEADLINE, MAX_FILE, POLICY } from "@/lib/shop";

const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" });

export function Documents() {
  const { ready, withSpace, ask, busy, notice, upload, uploadNewer } = useSession(), view = useViewer(), router = useRouter();
  const [docs, setDocs] = useState<Doc[] | null>(null), [working, setWorking] = useState<string | null>(null);
  const [done, setDone] = useState<Upload | null>(null), [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false), file = useRef<HTMLInputElement>(null);

  const refresh = useCallback(() => withSpace(getDocuments).then(setDocs, (e: Error) => setError(e.message)), [withSpace]);
  useEffect(() => { if (ready) void refresh(); }, [ready, refresh]);

  const send = async (name: string, act: () => Promise<Upload>) => {
    if (working) return;
    setWorking(name); setDone(null); setError(null);
    try { setDone(await act()); await refresh(); } catch (e) { setError((e as Error).message); } finally { setWorking(null); }
  };
  const add = (key: string, value: string | File) => { const b = new FormData(); b.set(key, value); return upload(b); };
  const sendFile = (f: File | undefined) => {
    if (!f) return;
    if (f.size > MAX_FILE) { setDone(null); setError("This file is over 4 MB. Please choose a smaller one."); return; }
    void send(f.name, () => add("file", f));
  };
  const policy = docs?.find((d) => d.title === POLICY);
  return (
    <div className="narrow">
      <h1>Documents</h1>
      {notice && <p className="glass notice" role="status">{notice}</p>}
      <div className="glass card">
        <p>The bot answers only from these. Upload a new version of a document and the old one stops being used at once.</p>
        {policy?.version === 2 && <div className="offer">
          <p><b>Try it:</b> the shop has a newer returns policy. It gives 30 days for opened items instead of 14.</p>
          <button className="btn" disabled={!!working} onClick={() => void send("the new policy", uploadNewer)}>Upload version 3</button>
        </div>}
      </div>
      <div aria-live="polite" className="status">
        {working && <p className="glass notice waiting"><i aria-hidden />Reading {working}…</p>}
        {done && <div className="glass notice good">
          <p><b>{done.replaced ? `Version ${done.version} replaces version ${done.replaced} of ${done.title}.` : `${done.title} was added.`}</b> The bot uses it from now on.</p>
          {done.title === POLICY && <button className="btn" disabled={busy} onClick={() => { void ask(HEADLINE); router.push("/"); }}>Ask about the 20-day return again</button>}
        </div>}
        {error && <p className="glass notice" role="alert">{error} {!docs && <button className="link" onClick={() => { setError(null); void refresh(); }}>Try again</button>}</p>}
      </div>
      <ul className="docs">
        {docs?.map((d) => (
          <li className="ticket" key={d.id}>
            <div className="glass body"><h2>{d.title}</h2><p>{d.source}</p>
              {d.drive && <p className="small">From the shop&apos;s Google Drive folder{d.drive_checked_at && `, last checked ${when(d.drive_checked_at)}`}</p>}</div>
            <div className="stub"><div><b>Version {d.version}</b><span>{d.pages ? `${d.pages} pages` : `${d.passages} sections`}</span>
              <button className="view" aria-label={`View document: ${d.title}`} onClick={() => view({ document_id: d.id, version: d.version, title: d.title })}><FileText aria-hidden />View document</button></div></div>
          </li>
        ))}
        {!docs && !error && <li className="glass notice">Loading the documents…</li>}
      </ul>
      {docs?.some((d) => d.drive) && <p className="glass notice">The bot reads the Google Drive folder every hour. Your copy keeps the documents it started with, so a change in Drive shows up when you start over.</p>}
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
          if (url) void send("the web page", () => add("url", url));
        }}>
          <label htmlFor="url">Or add a public web page</label>
          <div className="row"><input id="url" name="url" type="url" required maxLength={2000} placeholder="https://" /><button className="btn" disabled={!!working}>Add page</button></div>
        </form>
      </section>
    </div>
  );
}
