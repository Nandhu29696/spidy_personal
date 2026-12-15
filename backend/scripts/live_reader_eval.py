"""Live evaluation of the Reader (Gemini vision + code validation) on the
SYNTHETIC specimen images in eval_fixtures/specimens (make_specimens.py).

    .venv/Scripts/python -m scripts.live_reader_eval --repeats 3

Writes eval_results/<timestamp>_reader_<model>.json/.md with what actually
happened. Needs GEMINI_API_KEY in .env.
"""

import argparse
import asyncio
import json
import time
from datetime import date, datetime, timezone
from pathlib import Path

from app.compliance.reader import read_document
from app.core.config import get_settings
from app.providers.gemini import GeminiProvider

FIXTURES = Path("eval_fixtures/specimens")
TODAY = date(2026, 12, 9)

CASES = [
    {"file": "passport_page.jpg", "expect_status": "ok", "expect": {"doc_type": "passport", "expiry_date": "2027-03-11",
                                                                     "document_number": "T1234567"}},
    {"file": "id_card_clean.jpg", "expect_status": "ok", "expect": {"doc_type": "emirates_id", "expiry_date": "2026-12-03"}},  # type checked since W36
    {"file": "id_card_glare.jpg", "expect_status": "retake", "expect": {}},
    {"file": "not_a_document.jpg", "expect_status": "retake", "expect": {}},
    # The other six household types (W36, ADR 0037): generic synthetic layouts, dates printed in several formats.
    {"file": "residence_visa.jpg", "expect_status": "ok", "expect": {"doc_type": "residence_visa", "expiry_date": "2027-02-13",
                                                                      "document_number": "201/2025/7654321"}},
    {"file": "health_insurance.jpg", "expect_status": "ok", "expect": {"doc_type": "health_insurance", "expiry_date": "2026-12-31",
                                                                        "document_number": "HC-0042-7781"}},
    {"file": "driving_licence.jpg", "expect_status": "ok", "expect": {"doc_type": "driving_licence", "expiry_date": "2027-06-19",
                                                                       "document_number": "DL-55821"}},
    {"file": "vehicle_insurance.jpg", "expect_status": "ok", "expect": {"doc_type": "vehicle_insurance", "expiry_date": "2027-03-04",
                                                                         "document_number": "MTR-2026-00917"}},
    {"file": "vehicle_registration.jpg", "expect_status": "ok", "expect": {"doc_type": "vehicle_registration",
                                                                            "expiry_date": "2027-01-17", "document_number": "T-551203"}},
    {"file": "tenancy_contract.jpg", "expect_status": "ok", "expect": {"doc_type": "tenancy_contract", "expiry_date": "2027-04-30",
                                                                        "document_number": "TC-2026-3318"}},
]
# Document types with a case, for the offline check that all 8 are covered (tests/test_eval_sets.py).
# The two identity cards are read as passport and emirates_id.
COVERED = {"passport", "emirates_id", "residence_visa", "health_insurance", "driving_licence", "vehicle_insurance",
           "vehicle_registration", "tenancy_contract"}


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--pause", type=float, default=4.0)
    args = parser.parse_args()
    settings = get_settings()
    model = args.model or settings.gemini_model or "gemini-3.5-flash-lite"
    provider = GeminiProvider(api_key=settings.gemini_api_key, model=model, timeout_seconds=30)

    results = []
    for repeat in range(1, args.repeats + 1):
        for case in CASES:
            await asyncio.sleep(args.pause)
            image = (FIXTURES / case["file"]).read_bytes()
            started = time.perf_counter()
            error = None
            try:
                read = (await read_document(provider, image, "image/jpeg", TODAY)).as_dict()
            except Exception as exc:  # noqa: BLE001
                read, error = {}, f"{type(exc).__name__}: {getattr(exc, 'detail', exc)}"
            ms = int((time.perf_counter() - started) * 1000)
            checks = {"no_error": error is None, "status": read.get("status") == case["expect_status"]}
            for key, value in case["expect"].items():
                checks[key] = read.get(key) == value
            passed = all(checks.values())
            results.append({"repeat": repeat, "file": case["file"], "latency_ms": ms, "read": read, "error": error,
                            "checks": checks, "passed": passed})
            print(f"  [{repeat}] {case['file']:<22} {'PASS' if passed else 'FAIL'} {ms:>5} ms "
                  f"status={read.get('status')} type={read.get('doc_type')} expiry={read.get('expiry_date')} "
                  f"issues={read.get('issues')} {'' if passed else checks}", flush=True)

    summary = {
        "model": model, "ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "runs": len(results), "passed": sum(r["passed"] for r in results),
        "latency_ms_median": sorted(r["latency_ms"] for r in results)[len(results) // 2] if results else None,
    }
    out = Path("eval_results")
    out.mkdir(exist_ok=True)
    base = out / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}_reader_{model}"
    Path(f"{base}.json").write_text(json.dumps({"summary": summary, "results": results}, indent=2), encoding="utf-8")
    lines = [f"# Live Reader eval: {model}", "",
             f"Run at {summary['ran_at']}; synthetic specimen images (eval_fixtures/specimens); real Gemini vision.", "",
             f"- Runs: {summary['runs']}, passed: {summary['passed']}", f"- Median latency: {summary['latency_ms_median']} ms", "",
             "| Repeat | Image | Result | Status | Type | Expiry | Issues |", "|---|---|---|---|---|---|---|",
             *[f"| {r['repeat']} | {r['file']} | {'PASS' if r['passed'] else 'FAIL'} | {r['read'].get('status')} | "
               f"{r['read'].get('doc_type')} | {r['read'].get('expiry_date')} | {', '.join(r['read'].get('issues') or [])} |"
               for r in results], ""]
    Path(f"{base}.md").write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Wrote {base}.json / .md")


if __name__ == "__main__":
    asyncio.run(main())
