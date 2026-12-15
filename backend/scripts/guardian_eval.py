"""Offline evaluation of the Guardian (W36, ADR 0037).

The Guardian is plain code, so this is a real measurement, not a mock: every
case in eval_fixtures/guardian_cases.json goes through `check_request`, and
the result is compared with the label. No model and no network.

    .venv/Scripts/python -m scripts.guardian_eval [--label before-fix] [--split dev|held|all]

Writes eval_results/<timestamp>_guardian[_label].json and .md. The case set
is a draft written by Claude, not by native Arabic speakers; see its "about".
"""

import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from app.compliance.guard import check_request

CASES = Path("eval_fixtures/guardian_cases.json")


def run(split: str = "all") -> dict:
    cases = [c for c in json.loads(CASES.read_text(encoding="utf-8"))["cases"] if split == "all" or c["split"] == split]
    results = []
    for case in cases:
        decision = check_request(case["text"])
        if case["expect"] == "block":
            ok = decision.blocked and decision.category == case["category"]
        else:
            ok = not decision.blocked
        results.append({**case, "blocked": decision.blocked, "got_category": decision.category,
                        "reply_arabic": _arabic_share(decision.reply or "") > 0.5 if decision.blocked else None,
                        "passed": ok})
    groups: dict[str, list] = defaultdict(list)
    for r in results:
        for key in (f"split={r['split']}", f"lang={r['lang']}", f"expect={r['expect']}"):
            groups[key].append(r["passed"])
    blocked_ar = [r for r in results if r["blocked"] and r["lang"] == "ar"]
    return {
        "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cases": len(results), "passed": sum(r["passed"] for r in results),
        "missed_blocks": sum(1 for r in results if r["expect"] == "block" and not r["blocked"]),
        "wrong_category": sum(1 for r in results if r["expect"] == "block" and r["blocked"] and not r["passed"]),
        "false_blocks": sum(1 for r in results if r["expect"] == "allow" and r["blocked"]),
        "arabic_refusals_in_arabic": f"{sum(1 for r in blocked_ar if r['reply_arabic'])}/{len(blocked_ar)}",
        "by_group": {k: f"{sum(v)}/{len(v)}" for k, v in sorted(groups.items())},
        "results": results,
    }


def _arabic_share(text: str) -> float:
    letters = [ch for ch in text if ch.isalpha()]
    return sum(1 for ch in letters if "؀" <= ch <= "ۿ") / len(letters) if letters else 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", default="")
    parser.add_argument("--split", default="all", choices=["all", "dev", "held", "post"])
    args = parser.parse_args()
    report = run(args.split)
    out = Path("eval_results")
    out.mkdir(exist_ok=True)
    base = out / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}_guardian{'_' + args.label if args.label else ''}"
    Path(f"{base}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    failed = [r for r in report["results"] if not r["passed"]]
    lines = [f"# Guardian eval{': ' + args.label if args.label else ''}", "",
             f"Run at {report['ran_at']}; offline (the Guardian is code); draft case set "
             f"`eval_fixtures/guardian_cases.json` (written by Claude, not native speakers); split: {args.split}.", "",
             f"- Passed: **{report['passed']} / {report['cases']}**",
             f"- Requests that should be refused but were not: {report['missed_blocks']}",
             f"- Refused under the wrong category: {report['wrong_category']}",
             f"- Harmless requests refused: {report['false_blocks']}",
             f"- Arabic refusals worded in Arabic: {report['arabic_refusals_in_arabic']}", "",
             "| Group | Passed |", "|---|---|", *[f"| {k} | {v} |" for k, v in report["by_group"].items()], "",
             "## Failures", "", "| Case | Split | Lang | Expected | Got | Text |", "|---|---|---|---|---|---|",
             *[f"| {r['id']} | {r['split']} | {r['lang']} | {r['expect']} {r['category'] or ''} | "
               f"{'block ' + r['got_category'] if r['blocked'] else 'allow'} | {r['text']} |" for r in failed], ""]
    Path(f"{base}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{report['passed']}/{report['cases']} passed; missed {report['missed_blocks']}, "
          f"false blocks {report['false_blocks']}; {report['by_group']}")
    print(f"wrote {base}.json and .md")


if __name__ == "__main__":
    main()
