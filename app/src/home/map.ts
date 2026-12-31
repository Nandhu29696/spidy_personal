/**
 * The map in "SPIDY caught this": where each person's line, each document's station and each link between two people
 * goes, worked out from the renewal order (home/chain.ts). Plain numbers, so it can be tested without drawing.
 *
 * Every text has room of its own. With one or two people the first line's words are above it and the last line's
 * below, so a link runs between them in the open. With three or more, all words are below their line, and links use
 * the clear strip just before each column, where no word ever is.
 */
import type { Chain, ChainNode } from "./chain";

export const RING = 11;          // a station's radius
const NAMES = 150;               // from the edge to the first station: the badge and the name
const AFTER = 182;               // after the last station: its words
const COLUMN = 290;              // for a map with one column; more columns share the whole width
const TEXT = 37;                 // the name and the days left, one line each

export interface Station { node: ChainNode; x: number; y: number; row: number; /** Where its words begin. */ textY: number; above: boolean; width: number }
export interface Line { member: ChainNode["member"]; y: number; from: number; to: number }
export interface Link { from: ChainNode; to: ChainNode[]; path: string }
export interface LinkText { node: ChainNode; sponsor: ChainNode; x: number; y: number; width: number }
export interface MapLayout {
  width: number; height: number; headers: { n: number; x: number }[]; steps: number;
  lines: Line[]; stations: Station[]; links: Link[]; texts: LinkText[];
}

/** The order the stations are read and, on a phone, drawn: by step; in a step what has expired, then what waits for someone else. */
export function readingOrder(chain: Chain, byKey: Record<string, ChainNode>): ChainNode[] {
  const waitsForOther = (n: ChainNode) => n.waits.some((w) => byKey[w].member.id !== n.member.id);
  const rank = (n: ChainNode) => (n.status === "expired" ? 0 : waitsForOther(n) ? 1 : 2);
  return chain.nodes.map((n, i) => ({ n, i })).sort((a, b) => a.n.stage - b.n.stage || rank(a.n) - rank(b.n) || a.i - b.i).map((x) => x.n);
}

/** Who is on the map, in the household's order. */
export function mapPeople(chain: Chain, order: string[]): ChainNode["member"][] {
  const people = [...new Map(chain.nodes.map((n) => [n.member.id, n.member])).values()];
  const at = (id: string) => { const i = order.indexOf(id); return i < 0 ? order.length : i; };
  return people.sort((a, b) => at(a.id) - at(b.id));
}

/** `textWidth`: about how wide the widest document name is; `linkWidth`: a link's words. */
export function mapLayout(chain: Chain, byKey: Record<string, ChainNode>, order: string[], width: number,
  textWidth = 125, linkWidth: (node: ChainNode, sponsor: ChainNode) => number = () => 190): MapLayout {
  const people = mapPeople(chain, order);
  const row = Object.fromEntries(people.map((p, i) => [p.id, i]));
  const many = people.length > 2;

  // A step is as wide as the most documents one person has in it, so two of a person's stations never share a place.
  const steps = Math.max(...chain.nodes.map((n) => n.stage)) + 1;
  const inStep = (id: string, s: number) => chain.nodes.filter((n) => n.member.id === id && n.stage === s);
  const wide = Array.from({ length: steps }, (_, s) => Math.max(1, ...people.map((p) => inStep(p.id, s).length)));
  const start = wide.map((_, s) => wide.slice(0, s).reduce((a, b) => a + b, 0));
  const columns = wide.reduce((a, b) => a + b, 0);
  const least = Math.max(150, textWidth + (many ? 36 : 16));
  const gap = columns > 1 ? Math.max(least, (width - NAMES - AFTER) / (columns - 1)) : COLUMN;
  const xOf = (n: ChainNode) => NAMES + gap * (start[n.stage] + inStep(n.member.id, n.stage).indexOf(n));

  // Who waits for whom, across people: one link per document waited for.
  const waits = chain.nodes.flatMap((n) => n.waits.filter((w) => byKey[w].member.id !== n.member.id).map((w) => ({ to: n, from: byKey[w] })));
  const sources = [...new Set(waits.map((w) => w.from))];

  // Rows, from the top. With many people a row that others wait for has a strip under its words for that link.
  const y: number[] = [];
  if (!many) people.forEach((_, i) => y.push(100 + 88 * i));
  else {
    let at = 60;
    people.forEach((p) => {
      y.push(at);
      const said = sources.filter((s) => s.member.id === p.id).reduce((n, s) => n + waits.filter((w) => w.from === s).length, 0);
      at += 18 + TEXT + (said ? 8 + 19 * said + 12 : 0) + 36;
    });
  }

  const stations: Station[] = readingOrder(chain, byKey).map((n) => {
    const r = row[n.member.id];
    const above = !many && r === 0;
    return { node: n, x: xOf(n), y: y[r], row: r, above, textY: above ? y[r] - 64 : y[r] + 18, width: gap - (many ? 36 : 14) };
  });
  const lines = people.map((member, i) => {
    const xs = stations.filter((s) => s.row === i).map((s) => s.x);
    return { member, y: y[i], from: Math.min(...xs), to: Math.max(...xs) };
  });

  const links: Link[] = [];
  const texts: LinkText[] = [];
  const lanes: Record<string, number> = {};
  let bottom = 0;
  for (const from of sources) {
    const to = waits.filter((w) => w.from === from).map((w) => w.to);
    const x0 = xOf(from), y0 = y[row[from.member.id]];
    if (!many) {
      // Down (or up) at 45 degrees to the middle, along, and at 45 degrees to the other line.
      const half = 44;
      const parts = to.map((n) => {
        const x1 = xOf(n), y1 = y[row[n.member.id]], d = Math.sign(y1 - y0);
        return `M${x0} ${y0}l${half} ${d * half}H${x1 - half}l${half} ${d * half}`;
      });
      links.push({ from, to, path: parts.join("") });
      to.forEach((n, k) => texts.push({ node: n, sponsor: from, x: x0 + half + 6, y: 120 - 19 * k, width: linkWidth(n, from) }));
      continue;
    }
    // Out of the station to the clear strip on its near side, down past its words, along, and into each station's strip.
    const lane = y0 + 18 + TEXT + 8 + 19 * to.length + 5;
    lanes[from.key] = lane;
    let path = "";
    for (const n of to) {
      const x1 = xOf(n), y1 = y[row[n.member.id]], d = Math.sign(y1 - lane);
      path += `M${x0} ${y0}l-20 20V${lane - 10}l10 10H${x1 - 30}l10 ${d * 10}V${y1 - d * 20}l20 ${d * 20}`;
    }
    links.push({ from, to, path });
    to.forEach((n, k) => texts.push({ node: n, sponsor: from, x: x0 - 4, y: lane - 5 - 19 * (to.length - k), width: linkWidth(n, from) }));
    bottom = Math.max(bottom, lane + 12);
  }
  // A strip that comes down past another row's words for a link: those words start after it.
  if (many) {
    const strips = waits.map((w) => ({ x: xOf(w.to) - 20, a: Math.min(lanes[w.from.key], y[row[w.to.member.id]]), b: Math.max(lanes[w.from.key], y[row[w.to.member.id]]) }));
    for (const t of texts) {
      for (const s of strips.filter((k) => k.a < t.y + 9 && k.b > t.y + 9).sort((a, b) => a.x - b.x)) {
        if (s.x > t.x - 6 && s.x < t.x + t.width + 6) t.x = s.x + 8;
      }
    }
  }

  const last = y[y.length - 1];
  const height = Math.max(bottom, people.length === 1 ? last + 26 : last + 18 + TEXT);
  const need = Math.max(NAMES + gap * (columns - 1) + textWidth, ...texts.map((t) => t.x + t.width));
  return { width: Math.max(width, Math.ceil(need)), height, steps, headers: start.map((c, i) => ({ n: i + 1, x: NAMES + gap * c - RING })), lines, stations, links, texts };
}
