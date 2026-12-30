/** `after` is the full stop or comma that must stay on the same line as the mark. */
export type Span = { text: string; bold?: boolean } | { cite: number; after: string };
export type Block = { kind: "p"; spans: Span[] } | { kind: "ol" | "ul"; items: Span[][] };

/** Splits a line into plain text, **bold** and [1] marks. Anything else stays plain text. */
export function spans(line: string): Span[] {
  return line.split(/(\*\*[^*]+\*\*|\s*\[\d+\][.,;:!?]?)/).filter(Boolean).map((s) => {
    const cite = /^\s*\[(\d+)\]([.,;:!?]?)$/.exec(s);
    if (cite) return { cite: Number(cite[1]), after: cite[2]! };
    return s.startsWith("**") && s.endsWith("**") && s.length > 4 ? { text: s.slice(2, -2), bold: true } : { text: s };
  });
}

/** The small part of Markdown the models really use: paragraphs, lists and bold. */
export function blocks(text: string): Block[] {
  const out: Block[] = [];
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const item = /^(?:(\d+)[.)]|[-*•])\s+(.*)$/.exec(line);
    if (!item) { out.push({ kind: "p", spans: spans(line) }); continue; }
    const kind = item[1] ? "ol" : "ul", last = out.at(-1);
    if (last && last.kind === kind) last.items.push(spans(item[2]!));
    else out.push({ kind, items: [spans(item[2]!)] });
  }
  return out;
}

/** The word before a source mark, which stays on the mark's line. A very long one may break as usual. */
export function lastWord(text: string): string {
  const word = /\S+\s*$/.exec(text)?.[0] ?? "";
  return word.trim().length > 20 ? "" : word;
}

export const maskEmails = (s: string) => s.replace(/([\w.+-])[\w.+-]*@([\w-]+(?:\.[\w-]+)+)/g, "$1***@$2");

export const place = (c: { page: number | null; last_page: number | null }) =>
  c.page === null ? null : c.last_page && c.last_page !== c.page ? `pages ${c.page} to ${c.last_page}` : `page ${c.page}`;
