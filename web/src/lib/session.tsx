"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { RobotCheck } from "@/components/robot-check";
import { api, ApiError, post, type Handoff, type Reply, type Space } from "./api";
import { passRobotCheck } from "./robot";
import { maskEmails } from "./text";

export type Turn = {
  key: string; question: string; status: "waiting" | "done" | "failed";
  reply?: Reply; error?: string; final?: boolean; // final: asking again would not help
  handoff?: Handoff;
};
type Session = {
  ready: boolean; turns: Turn[]; busy: boolean; customLeft: number | null; notice: string | null; clearNotice: () => void;
  ask: (text: string) => Promise<void>; retry: (key: string) => Promise<void>;
  handOff: (key: string, contact: string) => Promise<void>;
  /** Runs `act` with this visitor's space. A space that has ended is replaced once. */
  withSpace: <T>(act: (s: Space) => Promise<T>) => Promise<T>;
  startOver: () => void;
  /** The bot on Telegram, opened with this visitor's own copy of the shop if they have one. */
  telegramLink: (bot: string) => string;
};

const Ctx = createContext<Session | null>(null);
const KEY = "cited-answers";
const VISITOR = "cited-visitor";
const ENDED = "Your one-hour demo space ended, so this is a fresh one. Files you added are gone.";

function load(): { space: Space | null; turns: Turn[] } {
  try { // storage can be blocked, for example inside another website
    const s = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (s?.space && Array.isArray(s.turns)) return s;
  } catch {}
  return { space: null, turns: [] };
}

/** A random id that outlives "Start over", so that doesn't hand out new custom questions. */
function visitor(): string | undefined {
  try {
    const id = localStorage.getItem(VISITOR) ?? crypto.randomUUID();
    localStorage.setItem(VISITOR, id);
    return id;
  } catch { return undefined; } // the service then counts by network
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const space = useRef<Space | null>(null);
  const opening = useRef<Promise<Space> | null>(null);
  const asking = useRef(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [customLeft, setCustomLeft] = useState<number | null>(null);

  useEffect(() => {
    const saved = load();
    space.current = saved.space;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the server can't read this browser's storage
    setTurns(saved.turns.filter((t) => t.status === "done"));
    setReady(true);
  }, []);

  const save = useCallback((list: Turn[]) => {
    try {
      localStorage.setItem(KEY, JSON.stringify({ space: space.current,
        turns: list.filter((t) => t.status === "done").map((t) => ({ ...t, question: maskEmails(t.question) })) }));
    } catch {}
  }, []);
  useEffect(() => { if (ready) save(turns); }, [ready, turns, save]);

  const open = useCallback(() => {
    if (space.current) return Promise.resolve(space.current);
    opening.current ??= passRobotCheck().then((robot_check) => post<Space>("/sandboxes", { robot_check }))
      .then((s) => (space.current = { id: s.id, expires_at: s.expires_at, conversation_id: s.conversation_id }))
      .finally(() => { opening.current = null; });
    return opening.current;
  }, []);

  const withSpace = useCallback(async <T,>(act: (s: Space) => Promise<T>): Promise<T> => {
    const first = await open();
    try {
      const r = await act(first);
      setTurns((t) => { save(t); return t; });
      return r;
    } catch (e) {
      if (!(e instanceof ApiError) || e.status !== 404 || Date.now() < Date.parse(first.expires_at) - 60_000) throw e;
      if (space.current?.id === first.id) space.current = null;
      const fresh = await open();
      setTurns((t) => t.filter((x) => x.status === "waiting"));
      setNotice(ENDED);
      return act(fresh);
    }
  }, [open, save]);

  const send = useCallback(async (key: string, question: string) => {
    if (asking.current) return;
    asking.current = true;
    setBusy(true);
    const change = (c: Partial<Turn>) => setTurns((list) => list.map((t) => (t.key === key ? { ...t, ...c } : t)));
    setTurns((list) => list.some((t) => t.key === key)
      ? list.map((t) => (t.key === key ? { key, question, status: "waiting" } : t))
      : [...list, { key, question, status: "waiting" }]);
    try {
      const reply = await withSpace((s) => post<Reply>(`/conversations/${s.conversation_id}/messages`, { text: question, visitor: visitor() }));
      setCustomLeft(reply.custom_left ?? null);
      change({ status: "done", reply });
    } catch (e) {
      change({ status: "failed", final: e instanceof ApiError && (e.status === 501 || e.status === 429), error: e instanceof ApiError ? e.message : "Something went wrong. Please try again." });
    } finally {
      asking.current = false;
      setBusy(false);
    }
  }, [withSpace]);

  const value = useMemo<Session>(() => ({
    ready, turns, busy, customLeft, notice, withSpace,
    clearNotice: () => setNotice(null),
    ask: (text) => send(`${Date.now()}-${Math.random()}`, text.trim()),
    retry: (key) => { const t = turns.find((x) => x.key === key); return t ? send(key, t.question) : Promise.resolve(); },
    handOff: async (key, contact) => {
      const s = space.current;
      if (!s) throw new ApiError(404, "This conversation has ended. Ask your question again first.");
      const handoff = await post<Handoff>(`/conversations/${s.conversation_id}/handoff`, { contact: contact || null });
      setTurns((list) => list.map((t) => (t.key === key ? { ...t, handoff } : t)));
    },
    telegramLink: (bot) => (space.current ? `${bot}?start=${space.current.id}` : bot),
    startOver: () => { space.current = null; setTurns([]); setNotice(null); },
  }), [ready, turns, busy, customLeft, notice, withSpace, send]);

  return <Ctx.Provider value={value}>{children}<RobotCheck /></Ctx.Provider>;
}

export function useSession() {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession needs SessionProvider");
  return s;
}

export const getDocuments = (s: Space) => api<import("./api").Doc[]>(`/sandboxes/${s.id}/documents`);
