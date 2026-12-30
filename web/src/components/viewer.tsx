"use client";
import { X } from "lucide-react";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type OpenedDoc } from "@/lib/api";
import { useSession } from "@/lib/session";
import { POLICY } from "@/lib/shop";
import { place } from "@/lib/text";

type Target = { document_id: string; version: number; title: string; passage_id?: number };
const Ctx = createContext<(t: Target) => void>(() => {});
export const useViewer = () => useContext(Ctx);

/** The document itself, with the cited passage marked. */
export function ViewerProvider({ children }: { children: ReactNode }) {
  const { withSpace, change } = useSession();
  const box = useRef<HTMLDialogElement>(null), mark = useRef<HTMLElement>(null);
  const [target, setTarget] = useState<Target | null>(null);
  const [doc, setDoc] = useState<OpenedDoc | null>(null);
  const [error, setError] = useState<string | null>(null);

  const open = useCallback((t: Target) => {
    setTarget(t); setDoc(null); setError(null);
    box.current?.showModal();
    withSpace((s) => api<OpenedDoc>(`/sandboxes/${s.id}/documents/${t.document_id}/versions/${t.version}`))
      .then((d) => { setDoc(d); if (d.title === POLICY) change({ viewed: true }); }, (e) => setError(e instanceof ApiError && e.status === 404
        ? "This document belonged to a demo space that has ended." : (e as Error).message));
  }, [withSpace, change]);
  useEffect(() => { if (doc) mark.current?.scrollIntoView({ block: "center" }); }, [doc]);

  const cited = doc?.passages.find((p) => p.id === target?.passage_id);
  const about = target && [`Version ${target.version}`, cited && place(cited),
    doc && doc.active_version > doc.version && `replaced by version ${doc.active_version}`].filter(Boolean).join(", ");
  return (
    <Ctx.Provider value={open}>
      {children}
      <dialog ref={box} className="glass viewer" aria-labelledby="viewer-title"
        onClick={(e) => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
        <div className="viewer-top">
          <div><h2 id="viewer-title">{target?.title}</h2><p>{about}</p></div>
          <button className="icon-btn" aria-label="Close document" onClick={() => box.current?.close()}><X aria-hidden /></button>
        </div>
        <div className="page" tabIndex={0} role="region" aria-label="Document text">
          {error && <p role="alert">{error}</p>}
          {!doc && !error && <p>Opening the document…</p>}
          {doc?.passages.map((p, i) => {
            const before = doc.passages[i - 1];
            return (
              <section key={p.id}>
                {p.page !== null && p.page !== before?.page && <p className="page-no">Page {p.page}</p>}
                {p.heading !== before?.heading && <h3>{p.heading}</h3>}
                <p>{p.id === target?.passage_id ? <mark ref={mark}>{p.text}</mark> : p.text}</p>
              </section>
            );
          })}
        </div>
      </dialog>
    </Ctx.Provider>
  );
}
