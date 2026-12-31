import { personalTheme, SPACE } from "../src/ui/theme";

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
  it("opens on the app's own background", () => {
    expect(readFileSync(join(__dirname, "../public/index.html"), "utf8").toUpperCase()).toContain(`BACKGROUND-COLOR: ${personalTheme.bg}`);
  });
});
