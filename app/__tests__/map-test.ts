// The map in "SPIDY caught this" (home/map.ts): drawn from the real renewal order, for any number of people and
// steps, with no line, link or word on top of another word.
import { familyChains } from "../src/home/chain";
import { mapLayout, MapLayout, readingOrder, RING } from "../src/home/map";
import type { MemberOverview, PlanStep } from "../src/lib";

const WORD = 125; // how wide the widest document name is, as Caught.tsx tells it
const step = (order: number, doc_type: string, after: string[]): PlanStep => ({
  order, doc_type, action: "", start_by: "2027-01-01", reason: "", blocked_by: null, verify_at: [], after,
});
/** A person with these documents: [type, days left, what it waits for]. */
const person = (id: string, relationship: string, docs: [string, number, string[]][], sponsor?: string): MemberOverview => ({
  id, name: `${id[0].toUpperCase()}${id.slice(1)} Haddad`, relationship, sponsor_id: sponsor, severity: "due",
  documents: docs.map(([doc_type, days_left]) => ({ doc_type, label: doc_type, expiry_date: "2027-01-01", days_left, status: days_left < 0 ? "expired" : "due" })),
  steps: docs.map(([type, , after], i) => step(i + 1, type, after)),
});
const omar = person("omar", "self", [["health_insurance", 12, []], ["residence_visa", 26, ["health_insurance"]], ["emirates_id", 26, ["residence_visa"]]]);
const child = (id: string) => person(id, "child", [["passport", -3, []], ["residence_visa", 30, ["passport", "sponsor:Omar"]], ["emirates_id", 30, ["residence_visa"]]], "omar");
const car = person("omar", "self", [["vehicle_insurance", 9, []], ["passport", 20, []], ["health_insurance", 12, []],
  ["residence_visa", 26, ["health_insurance", "passport"]], ["emirates_id", 26, ["residence_visa"]]]);

const layout = (people: MemberOverview[], width: number): MapLayout => {
  const { main, byKey } = familyChains(people);
  return mapLayout(main!, byKey, people.map((p) => p.id), width, WORD, () => 170);
};

type Box = { name: string; x0: number; x1: number; y0: number; y1: number };
type Segment = { name: string; x0: number; y0: number; x1: number; y1: number };

function segments(map: MapLayout): Segment[] {
  const all: Segment[] = map.lines.map((l) => ({ name: `line ${l.member.id}`, x0: l.from, x1: l.to, y0: l.y, y1: l.y }));
  for (const link of map.links) {
    let x = 0, y = 0;
    for (const [, c, rest] of link.path.matchAll(/([MlHV])([^MlHV]*)/g)) {
      const [a, b] = rest.trim().split(/[ ,]+/).map(Number);
      const [nx, ny] = c === "M" ? [a, b] : c === "l" ? [x + a, y + b] : c === "H" ? [a, y] : [x, a];
      if (c !== "M") all.push({ name: `link ${link.from.key}`, x0: x, y0: y, x1: nx, y1: ny });
      [x, y] = [nx, ny];
    }
  }
  return all;
}
const words = (map: MapLayout): Box[] => [
  ...map.headers.map((h) => ({ name: `step ${h.n}`, x0: h.x, x1: h.x + 80, y0: 0, y1: 18 })),
  ...map.lines.map((l) => ({ name: `name ${l.member.id}`, x0: 0, x1: 128, y0: l.y - 14, y1: l.y + 14 })),
  ...map.stations.map((s) => ({ name: s.node.key, x0: s.x - RING, x1: s.x - RING + WORD, y0: s.textY, y1: s.textY + 37 })),
  ...map.texts.map((t) => ({ name: `why ${t.node.key}`, x0: t.x, x1: t.x + t.width, y0: t.y, y1: t.y + 18 })),
];
function clashes(map: MapLayout): string[] {
  const boxes = words(map), found: string[] = [];
  boxes.forEach((a, i) => boxes.slice(i + 1).forEach((b) => {
    if (a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1) found.push(`${a.name} on ${b.name}`);
  }));
  for (const s of segments(map)) {
    const n = Math.max(1, Math.ceil(Math.hypot(s.x1 - s.x0, s.y1 - s.y0)));
    for (const b of boxes) {
      for (let k = 0; k <= n; k++) {
        const x = s.x0 + ((s.x1 - s.x0) * k) / n, y = s.y0 + ((s.y1 - s.y0) * k) / n;
        if (x > b.x0 && x < b.x1 && y > b.y0 && y < b.y1) { found.push(`${s.name} through ${b.name}`); break; }
      }
    }
  }
  for (const b of boxes) if (b.x0 < 0 || b.y0 < 0 || b.x1 > map.width || b.y1 > map.height) found.push(`${b.name} outside`);
  return found;
}

describe("the renewals map", () => {
  it("follows the design for the demo family", () => {
    const map = layout([omar, child("adam")], 1202);
    expect(map.headers.map((h) => h.x)).toEqual([139, 429, 719, 1009]);
    expect(map.lines.map((l) => [l.member.id, l.y, l.from, l.to])).toEqual([["omar", 100, 150, 730], ["adam", 188, 150, 1020]]);
    expect(map.links.map((l) => l.path)).toEqual(["M440 100l44 44H686l44 44"]);
  });

  it("spreads the stations evenly over the whole width of a large screen", () => {
    const map = layout([omar, child("adam")], 1556);
    expect(map.headers.map((h) => h.x)).toEqual([139, 547, 955, 1363]);
    expect(map.width).toBeLessThanOrEqual(1556);
  });

  it.each([
    ["one person", [omar]],
    ["two people", [omar, child("adam")]],
    ["three people", [omar, child("adam"), child("sara")]],
    ["five people", [omar, child("adam"), child("sara"), child("zayd"), child("noor")]],
    ["the sponsor last", [child("adam"), child("sara"), omar]],
    ["two documents in one step", [car]],
    ["two documents in one step, and a child", [car, child("adam")]],
  ])("puts nothing on top of a word: %s", (_, people) => {
    for (const width of [680, 900, 1202, 1556]) expect(clashes(layout(people, width))).toEqual([]);
  });

  it("gives every document its own station and every wait between people its link", () => {
    const map = layout([omar, child("adam"), child("sara")], 1202);
    expect(new Set(map.stations.map((s) => `${s.x},${s.y}`)).size).toBe(9);
    expect(map.links.flatMap((l) => l.to.map((n) => `${l.from.key}>${n.key}`))).toEqual(["omar:residence_visa>adam:residence_visa", "omar:residence_visa>sara:residence_visa"]);
  });

  it("grows wider than the card instead of squeezing the words", () => {
    expect(layout([omar, child("adam")], 500).width).toBeGreaterThan(500);
  });

  it("is read by step: what has expired first, then what waits for someone else", () => {
    const { main, byKey } = familyChains([omar, child("adam")]);
    expect(readingOrder(main!, byKey).map((n) => n.key)).toEqual([
      "adam:passport", "omar:health_insurance", "omar:residence_visa", "adam:residence_visa", "omar:emirates_id", "adam:emirates_id"]);
  });
});
