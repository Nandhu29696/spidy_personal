"""Gap check: does TRACEABILITY.md cover every blueprint item, with evidence?

Usage:  python docs/scripts/trace_check.py [--list]

It extracts the required items straight from SPIDY_PERSONAL_BLUEPRINT.md, so a
missing row cannot hide behind a hand-made list:
  screens §19.4-19.21 (x 6 states), components §19.3, modules §5.3-5.13,
  permission matrix §5.13.1, workflows §16.3-16.10, agents §20.3-20.14,
  tables §12.3-12.5, endpoints §14.10, integrations §15.2, gates §25.5, tasks §29.2,
  plus every frame named in design/FIGMA_SPEC.md §6.

Then it checks TRACEABILITY.md:
  - every item has a row (matched on the row's ID column);
  - every "Done" row has evidence; every "Deferred" row names a reason and a target phase.
Exits 1 when anything is missing. Prints counts by status.
"""
from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BLUEPRINT = ROOT / "SPIDY_PERSONAL_BLUEPRINT.md"
TRACE = ROOT / "TRACEABILITY.md"
SPEC = ROOT / "design" / "FIGMA_SPEC.md"

STATES = ("DEFAULT", "LOADING", "EMPTY", "ERROR", "OFFLINE", "DENIED")
STATUSES = {"Done", "In progress", "Built", "Not started", "Deferred", "N/A"}


def section(text: str, start: str, end: str) -> str:
    """Text from the heading line starting with `start` up to the next heading starting with `end`."""
    i = text.index("\n" + start)
    j = text.index("\n" + end, i + 1)
    return text[i:j]


def table_rows(block: str) -> list[list[str]]:
    rows = []
    for line in block.splitlines():
        if line.startswith("|") and not re.match(r"^\|\s*-", line):
            rows.append([c.strip() for c in line.strip().strip("|").split("|")])
    return rows[1:] if rows else rows  # drop the header


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("`", "")).strip()


def required_items() -> list[tuple[str, str, str]]:
    """(key, blueprint ref, item) for every item the blueprint requires."""
    bp = BLUEPRINT.read_text(encoding="utf-8")
    items: list[tuple[str, str, str]] = []

    for m in re.finditer(r"^### (19\.\d+) Screen (\d+): (.+)$", bp, re.M):
        n = int(m.group(2))
        for st in STATES:
            items.append((f"SCR-{n:02d}-{st}", f"§{m.group(1)}", f"{m.group(3)}: {st.lower()}"))

    for row in table_rows(section(bp, "### 19.3 ", "**Standard states")):
        for name in re.findall(r"`([A-Za-z]+)`", row[0]):
            items.append((f"CMP-{name}", "§19.3", name))

    for m in re.finditer(r"^### (5\.\d+) Module ([A-K]): (.+)$", bp, re.M):
        items.append((f"MOD-{m.group(2)}", f"§{m.group(1)}", m.group(3)))

    for row in table_rows(section(bp, "#### 5.13.1 ", "N8 (marketing")):
        items.append((f"PM-{int(row[0]):02d}", "§5.13.1", norm(row[1])))

    for m in re.finditer(r"^### (16\.\d+) Workflow (\d): (.+)$", bp, re.M):
        items.append((f"WF-{m.group(2)}", f"§{m.group(1)}", m.group(3).strip('"')))

    for m in re.finditer(r"^### (20\.\d+) (P\d+) (.+?) \[", bp, re.M):
        items.append((f"AG-{m.group(2)}", f"§{m.group(1)}", m.group(3)))

    for sec, schema, end in (("12.3", "core", "### 12.4 "), ("12.4", "ai", "### 12.5 "), ("12.5", "personal", "### 12.6 ")):
        for row in table_rows(section(bp, f"### {sec} ", end)):
            for name in re.findall(r"`([a-z_]+)`", row[0]):
                items.append((f"TBL-{schema}.{name}", f"§{sec}", f"{schema}.{name}"))

    api = section(bp, "### 14.10 ", "### 14.11 ")
    built, target = api.split("**Target endpoints**")
    seen: set[str] = set()
    for part, tag in ((built, "B"), (target, "T")):
        col = 1
        for row in table_rows(part):
            prev = ""
            for chunk in re.findall(r"`([^`]+)`", row[col]):
                c = norm(chunk)
                if c.startswith("/"):
                    # A continuation such as `/register/verify` after `POST /auth/passkey/register/options`.
                    # In the target table these are the built approve/cancel routes ("built ... kept"): skip.
                    if tag == "T" or not prev:
                        continue
                    method, path = prev.split(" ", 1)
                    keep = path.rstrip("/").split("/")[: -len(c.strip("/").split("/"))]
                    c = f"{method} {'/'.join(keep)}{c}"
                elif not re.match(r"^(GET|POST|PUT|PATCH|DELETE)(/(GET|POST|PUT|PATCH|DELETE))*\s", c):
                    continue
                else:
                    prev = c
                if c not in seen:
                    seen.add(c)
                    items.append((f"API-{tag}:{c}", "§14.10", c))

    for row in table_rows(section(bp, "### 15.2 ", "### 15.3 ")):
        items.append((f"INT-{norm(row[0])}", "§15.2", f"{norm(row[0])} ({row[2]})"))

    for i, row in enumerate(table_rows(section(bp, "### 25.5 ", "### 25.6 ")), 1):
        items.append((f"GATE-{i}", "§25.5", norm(row[0])))

    for row in table_rows(section(bp, "### 29.2 ", "### 29.3 ")):
        items.append((f"PP-{row[0]}", "§29.2", norm(row[1])))

    spec = SPEC.read_text(encoding="utf-8")
    screens = section(spec, "## 6. Screens", "## 7. ")
    for frame in sorted(set(re.findall(r"`((?:M|W|T|AR|ARW)/\d{2} [^`]+)`", screens))):
        items.append((f"FRM-{frame}", "FIGMA_SPEC §6", frame))
    return items


def trace_rows() -> dict[str, dict[str, str]]:
    rows: dict[str, dict[str, str]] = {}
    header: list[str] | None = None
    for line in TRACE.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|") or re.match(r"^\|\s*-", line):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells[0] == "ID":
            # Only the main table (it has a "Blueprint ref" column); skip other tables such as disagreements.
            header = cells if "Blueprint ref" in cells else None
            continue
        if header and len(cells) == len(header):
            row = dict(zip(header, cells))
            rows[row["ID"].strip("`")] = row
    return rows


def main() -> int:
    items = required_items()
    if "--list" in sys.argv:
        for key, ref, item in items:
            print(f"{key}\t{ref}\t{item}")
        return 0
    rows = trace_rows()
    problems: list[str] = []
    for key, ref, item in items:
        if key not in rows:
            problems.append(f"MISSING  {key}  ({ref} {item})")
    for key, row in rows.items():
        st = row.get("Status", "")
        if st not in STATUSES:
            problems.append(f"BAD STATUS  {key}: {st!r}")
        if st == "Done" and not row.get("Evidence", "").strip(" -"):
            problems.append(f"DONE WITHOUT EVIDENCE  {key}")
        if st == "Deferred" and not re.search(r"Phase \d", row.get("Evidence", "") + row.get("Phase", "")):
            problems.append(f"DEFERRED WITHOUT TARGET PHASE  {key}")
        if st == "N/A" and not row.get("Evidence", "").strip(" -"):
            problems.append(f"N/A WITHOUT REASON  {key}")
    counts = Counter(r.get("Status", "?") for r in rows.values())
    required = {k for k, _, _ in items}
    print(f"Blueprint items required: {len(required)}; rows in TRACEABILITY.md: {len(rows)}")
    print("By status: " + ", ".join(f"{s} {counts.get(s, 0)}" for s in ("Done", "In progress", "Built", "Not started", "Deferred", "N/A")))
    missing = sum(1 for p in problems if p.startswith("MISSING"))
    print(f"Missing: {missing}")
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("No gaps: every blueprint item has a row, and every Done/Deferred/N-A row is justified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
