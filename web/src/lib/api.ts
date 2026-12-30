export type Citation = {
  number: number; document_id: string; title: string; version: number; heading: string;
  page: number | null; last_page: number | null; passage_id: number; text: string;
};
export type Order = { order_no: string; status: string; expected: string; items: string };
export type Reply = {
  id: number; kind: "answer" | "not_sure" | "order" | "question" | "chat" | "unavailable" | "used_up";
  text: string; citations: Citation[]; order: Order | null; offer_person: boolean; retry: boolean;
  saved?: boolean; // written earlier by a model, not just now
  custom_left?: number | null; // questions of their own this visitor can still ask today
};
export type Doc = {
  id: string; title: string; version: number; source: string; pages: number | null; passages: number;
  drive: boolean; drive_checked_at: string | null; // comes from the shop's Google Drive folder
};
export type OpenedDoc = {
  id: string; title: string; active_version: number; version: number; pages: number | null;
  passages: { id: number; heading: string; page: number | null; last_page: number | null; text: string }[];
};
export type Space = { id: string; expires_at: string; conversation_id: string };
export type Upload = { id: string; title: string; version: number; replaced: number | null };
export type Gap = { question: string; times: number; last_asked: string };
export type Handoff = {
  id: number;
  contact: string | null; delivered: boolean;
  transcript: { role: "customer" | "bot"; text: string; created_at: string }[];
};

/** `message` is always safe to show. Status 0 means the service could not be reached. */
export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

const UNREACHABLE = "The bot can't be reached right now. Check your connection and try again in a minute.";

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { signal: AbortSignal.timeout(60_000), ...init });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || body === null) throw new ApiError(res.status, typeof body?.error === "string" ? body.error : UNREACHABLE);
  return body as T;
}

export const post = <T,>(path: string, body: unknown = {}) =>
  api<T>(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
