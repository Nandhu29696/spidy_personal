import { dayTheme, nightTheme, SPACE, THEME_KEY } from "../src/ui/theme";

// Node's own modules, which this app has no type definitions for.
declare const require: (name: string) => any;
declare const __dirname: string;
const { readdirSync, readFileSync, statSync } = require("fs");
const { join } = require("path");

const files = (dir: string): string[] => readdirSync(dir).flatMap((f: string) => {
  const p = join(dir, f);
  return statSync(p).isDirectory() ? files(p) : p.endsWith(".tsx") ? [p] : [];
});
const sources = files(join(__dirname, "../src")).map((p) => [p, readFileSync(p, "utf8") as string] as const);
/** Indents that line up with an icon or avatar beside them, and the switch's and counter's own insides. */
const FITTED = [3, 31, 36, 50];

describe("The design rules", () => {
  it("keeps every gap, padding and margin on the 8px scale", () => {
    const off = sources.flatMap(([p, s]) => [...s.matchAll(/\b(?:gap|padding[A-Za-z]*|margin[A-Za-z]*): -?(\d+)\b/g)]
      .filter((m) => !SPACE.includes(+m[1]) && !FITTED.includes(+m[1])).map((m) => `${p}: ${m[0]}`));
    expect(off).toEqual([]);
  });
  it("takes colours from the theme (the drawn sample document is a picture)", () => {
    const own = sources.filter(([p]) => !/theme\.tsx|SampleFile\.tsx/.test(p)).flatMap(([p, s]) => [...s.matchAll(/["'`]#[0-9a-f]{6}\b/gi)].map((m) => `${p}: ${m[0]}`));
    expect(own).toEqual([]);
  });
  it("opens on the chosen theme's own background", () => {
    const page = (f: string) => readFileSync(join(__dirname, "../public", f), "utf8") as string;
    expect(page("index.html").toUpperCase()).toContain(`BACKGROUND-COLOR: ${dayTheme.bg}`);
    expect(page("index.html")).toContain('src="/theme.js"');
    expect(page("theme.js")).toContain(nightTheme.bg);
    expect(page("theme.js")).toContain(`"${THEME_KEY}"`);
  });
  it.each([["Day", dayTheme], ["Night", nightTheme]] as const)("keeps every text readable in %s: at least 4.5 to 1", (_, t) => {
    const light = (hex: string) => {
      const [r, g, b] = [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    };
    const ratio = (a: string, b: string) => (Math.max(light(a), light(b)) + 0.05) / (Math.min(light(a), light(b)) + 0.05);
    const surfaces = [t.bg, t.panel, t.panel2, t.raised];
    const pairs: [string, string][] = [
      ...[t.text, t.muted, t.accent, t.due, t.expired, t.violet].flatMap((c) => surfaces.map((b) => [c, b] as [string, string])),
      ...t.avatars.flatMap((c) => [[c, t.panel], [t.onAvatar, c]] as [string, string][]),
      [t.onAccent, t.accent], [t.accent, t.accentTint], [t.onHero, t.hero], [t.heroMuted, t.hero], [t.onHeroButton, t.heroButton],
      [t.onExpired, t.expired], [t.text, t.approved], [t.muted, t.approved], [t.ok, t.approved], [t.text, t.expiredTint], [t.expired, t.expiredTint],
    ];
    expect(pairs.map(([a, b]) => [a, b, +ratio(a, b).toFixed(2)]).filter(([, , n]) => +n < 4.5)).toEqual([]);
    expect(ratio(t.lineStrong, t.panel)).toBeGreaterThan(3);
  });
});
