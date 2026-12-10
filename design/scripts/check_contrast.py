"""Recompute WCAG 2.2 contrast for every allowed colour pair in design/tokens.json.

Usage:  python design/scripts/check_contrast.py [--markdown]

- Reads design/tokens.json (Tokens Studio format) and two pair lists:
  design/contrast-pairs.json for the blueprint palette (token set `core`) and
  design/contrast-pairs-brand.json for the SPIDY Night palette (token set `brand`).
- Text pairs must reach 4.5:1 (SC 1.4.3). Non-text pairs must reach 3:1 (SC 1.4.11).
- Pairs listed as "forbidden" must really fail; if one passes, the rule is stale.
- The §19.2 ratios quoted in the blueprint are recomputed as a cross-check.
- Exits 1 and prints FAIL lines if anything is wrong. No dependencies beyond the stdlib.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

DESIGN = Path(__file__).resolve().parents[1]
TEXT_MIN, NONTEXT_MIN = 4.5, 3.0

# Ratios printed in SPIDY_PERSONAL_BLUEPRINT.md §19.2: (fg, bg, quoted ratio).
BLUEPRINT_QUOTES = [
    ("text", "panel", 15.84), ("text", "bg", 14.31), ("text", "panel2", 13.47),
    ("muted", "panel", 5.13), ("muted", "bg", 4.64), ("muted", "panel2", 4.37),
    ("mutedStrong", "panel2", 5.28),
    ("onAccent", "accent", 5.23), ("accent", "panel", 5.23), ("accent", "panel2", 4.44),
    ("accent2", "panel", 2.93), ("accent2Text", "panel", 5.75),
    ("status.ok", "panel", 3.41), ("status.okText", "panel", 5.77),
    ("#C58A00", "panel", 2.996), ("status.dueText", "panel", 5.54),
    ("status.urgent", "panel", 3.66), ("status.urgentText", "panel", 5.91),
    ("status.expired", "panel", 5.20), ("status.expired", "panel2", 4.42), ("status.expiredText", "panel2", 5.82),
    ("line", "panel", 1.36), ("lineStrong", "panel", 3.70), ("focus", "bg", 5.94),
]


def load_colors(token_set: str = "core") -> dict[str, str]:
    tokens = json.loads((DESIGN / "tokens.json").read_text(encoding="utf-8"))
    flat: dict[str, str] = {}

    def walk(node: dict, path: list[str]) -> None:
        for key, val in node.items():
            if isinstance(val, dict) and "value" in val and val.get("type") == "color":
                flat[".".join(path + [key])] = val["value"]
            elif isinstance(val, dict):
                walk(val, path + [key])

    walk(tokens[token_set]["color"], [])
    ref = re.compile(r"^\{" + token_set + r"\.color\.(.+)\}$")
    for _ in range(5):  # resolve aliases such as {core.color.status.ok}
        for k, v in flat.items():
            m = ref.match(v)
            if m:
                flat[k] = flat[m.group(1)]
    return flat


def to_rgb(value: str, colors: dict[str, str], under: tuple[float, float, float] | None = None) -> tuple[float, float, float]:
    hexv = colors.get(value, value)
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?", hexv):
        raise SystemExit(f"FAIL unknown colour or token: {value!r}")
    r, g, b = (int(hexv[i:i + 2], 16) for i in (1, 3, 5))
    if len(hexv) == 9:  # composite an alpha colour over the surface under it
        a = int(hexv[7:9], 16) / 255
        base = under or (255, 255, 255)
        r, g, b = (a * c + (1 - a) * u for c, u in zip((r, g, b), base))
    return (r, g, b)


def luminance(rgb: tuple[float, float, float]) -> float:
    def ch(c: float) -> float:
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg: str, bg: str, colors: dict[str, str]) -> float:
    b = to_rgb(bg, colors)
    f = to_rgb(fg, colors, under=b)
    hi, lo = sorted((luminance(f), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


PALETTES = [("core", "contrast-pairs.json", BLUEPRINT_QUOTES), ("brand", "contrast-pairs-brand.json", [])]


def main() -> int:
    md = "--markdown" in sys.argv
    bad = 0
    for token_set, pairs_file, quotes in PALETTES:
        if not (DESIGN / pairs_file).exists():
            continue
        if not md:
            print(f"== Palette `{token_set}` ({pairs_file})")
        bad += check(token_set, pairs_file, quotes, md)
    if bad:
        return 1
    if not md:
        print("All contrast checks pass.")
    return 0


def check(token_set: str, pairs_file: str, quotes: list, md: bool) -> int:
    colors = load_colors(token_set)
    spec = json.loads((DESIGN / pairs_file).read_text(encoding="utf-8"))
    failures: list[str] = []
    rows: list[tuple[str, str, str, float, float, str]] = []

    for pair in spec["pairs"]:
        need = TEXT_MIN if pair["kind"] == "text" else NONTEXT_MIN
        for bg in pair["bg"]:
            r = ratio(pair["fg"], bg, colors)
            ok = r >= need
            rows.append((pair["fg"], bg, pair["kind"], r, need, "pass" if ok else "FAIL"))
            if not ok:
                failures.append(f"FAIL {pair['kind']} {pair['fg']} on {bg}: {r:.2f}:1 < {need}:1 ({pair['use']})")

    for rule in spec["forbidden"]:
        r = ratio(rule["fg"], rule["bg"], colors)
        if r >= TEXT_MIN:
            failures.append(f"FAIL stale rule: forbidden {rule['fg']} on {rule['bg']} actually passes at {r:.2f}:1")

    for fg, bg, quoted in quotes:
        r = ratio(fg, bg, colors)
        if abs(r - quoted) > 0.02:
            failures.append(f"FAIL blueprint §19.2 quotes {fg} on {bg} as {quoted}, recomputed {r:.3f}")

    if md:
        print(f"\n**Palette `{token_set}`**\n")
        print("| Foreground | Background | Kind | Ratio | Needs | Result |\n|---|---|---|---|---|---|")
        for fg, bg, kind, r, need, res in rows:
            print(f"| `{fg}` | `{bg}` | {kind} | {r:.2f}:1 | {need}:1 | {res} |")
    else:
        for fg, bg, kind, r, need, res in rows:
            print(f"{res:4}  {kind:7}  {fg:22} on {bg:15} {r:6.2f}:1  (needs {need})")
        print(f"\n{len(rows)} allowed pairs, {len(spec['forbidden'])} forbidden pairs, {len(quotes)} blueprint ratios cross-checked.\n")

    if failures:
        print("\n" + "\n".join(failures), file=sys.stderr)
        print(f"\n{len(failures)} contrast problem(s) in `{token_set}`. Fix the tokens or the pair list.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
