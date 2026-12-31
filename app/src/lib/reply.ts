/** How a reply reads: paragraphs, headings and list items, with the model's Markdown marks taken out. */
export type Piece = { text: string; bold?: boolean };
/** `check` is one line of a trip check: `status` and its own word, and the document in `mark`. */
export type Block = { kind: "text" | "heading" | "item" | "check"; mark?: string; status?: "blocked" | "caution"; word?: string; pieces: Piece[] };

const ITEM = /^\s*(?:([\d٠-٩]{1,2})[.)]|[•*\-–])\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;
/** The short name an item opens with, before ": ", " (" or a dash: "Backend Engineer (microservices)". */
const LEAD = /^(.{2,60}?)(?=:(?:\s|$)|\s\(|\s[–—-]\s)/;

// A trip check as SPIDY's own code writes it (backend app/agent/trip.py): a fixed first line, then one line for each
// document with its status in brackets. Only these exact lines become rows; anything else stays as it was written.
const TRIP = /^(?:(?:Not ready yet|Nearly ready, with cautions) for|(?:المستندات غير جاهزة بعد|المستندات شبه جاهزة، مع تنبيهات) لرحلة) .+:$/;
const CHECK = /^• (.+?) \((blocked|caution|يمنع السفر|تنبيه)\): (.+)$/;
const upper = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function pieces(line: string): Piece[] {
  return line.split(/(\*\*\S(?:.*?\S)?\*\*)/).filter(Boolean).map((part) =>
    (/^\*\*.+\*\*$/.test(part) ? { text: part.slice(2, -2), bold: true } : { text: part }));
}

function item(body: string): Piece[] {
  const marked = pieces(body);
  if (marked.some((p) => p.bold)) return marked;
  const lead = LEAD.exec(body)?.[1];
  return lead ? [{ text: lead, bold: true }, { text: body.slice(lead.length) }] : marked;
}

export function replyBlocks(reply: string): Block[] {
  const out: Block[] = [];
  let open = false;  // the last line can still be continued
  let trip = false;  // inside a trip check's list
  for (const line of reply.split(/\r?\n/)) {
    if (!line.trim()) { open = false; continue; }
    const check = trip ? CHECK.exec(line.trim()) : null;
    if (check) {
      out.push({ kind: "check", mark: check[1], status: check[2] === "blocked" || check[2] === "يمنع السفر" ? "blocked" : "caution", word: upper(check[2]),
        pieces: [{ text: upper(check[3]) }] });
      open = false;
      continue;
    }
    trip = TRIP.test(line.trim());
    if (trip) {
      out.push({ kind: "heading", pieces: [{ text: line.trim().slice(0, -1), bold: true }] });
      open = false;
      continue;
    }
    const heading = HEADING.exec(line);
    const found = ITEM.exec(line);
    const last = out[out.length - 1];
    if (heading) out.push({ kind: "heading", pieces: [{ text: heading[1].replace(/\*\*/g, ""), bold: true }] });
    else if (found) out.push({ kind: "item", mark: found[1] ? `${found[1]}.` : "•", pieces: item(found[2]) });
    else if (open && last.kind !== "heading") last.pieces.push({ text: "\n" }, ...pieces(line.trim()));
    else out.push({ kind: "text", pieces: pieces(line.trim()) });
    open = true;
  }
  return out;
}

/** The paragraph a reply opens with, or null when it opens with a list, a heading or the words that lead into a list. */
export function opening(reply: string): string | null {
  const lines: string[] = [];
  for (const line of reply.trim().split(/\r?\n/)) {
    if (!line.trim() || ITEM.test(line) || HEADING.test(line)) break;
    lines.push(line.trim());
  }
  const text = lines.join("\n");
  return text && !/[:：]\**$/.test(text) ? text : null;
}

/** Is this reply written in Arabic? Its layout follows its own language, whatever the screen's. A Latin name inside it changes nothing. */
export function isArabic(reply: string): boolean {
  const arabic = (reply.match(/[\u0621-\u064a]/g) ?? []).length;
  return arabic > 0 && arabic * 2 >= (reply.match(/[A-Za-z]/g) ?? []).length;
}

/** The same reply as plain words, for copying, reading aloud and one-line previews. */
export function plainReply(reply: string): string {
  return reply.replace(/\*\*(\S(?:.*?\S)?)\*\*/g, "$1").replace(/^\s*#{1,6}\s+/gm, "").replace(/^(\s*)[*-]\s+/gm, "$1• ")
    .replace(/\*\*/g, "");
}
