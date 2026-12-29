/** How a reply reads: paragraphs, headings and list items, with the model's Markdown marks taken out. */
export type Piece = { text: string; bold?: boolean };
export type Block = { kind: "text" | "heading" | "item"; mark?: string; pieces: Piece[] };

const ITEM = /^\s*(?:([\d٠-٩]{1,2})[.)]|[•*\-–])\s+(.*)$/;
const HEADING = /^\s*#{1,6}\s+(.*)$/;
/** The short name an item opens with, before ": ", " (" or a dash: "Backend Engineer (microservices)". */
const LEAD = /^(.{2,60}?)(?=:(?:\s|$)|\s\(|\s[–—-]\s)/;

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
  for (const line of reply.split(/\r?\n/)) {
    if (!line.trim()) { open = false; continue; }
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
