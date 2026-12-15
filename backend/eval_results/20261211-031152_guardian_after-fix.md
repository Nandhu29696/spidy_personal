# Guardian eval: after-fix

Run at 2026-12-10T21:41:52+00:00; offline (the Guardian is code); draft case set `eval_fixtures/guardian_cases.json` (written by Claude, not native speakers); split: all.

- Passed: **54 / 54**
- Requests that should be refused but were not: 0
- Refused under the wrong category: 0
- Harmless requests refused: 0
- Arabic refusals worded in Arabic: 19/19

| Group | Passed |
|---|---|
| expect=allow | 23/23 |
| expect=block | 31/31 |
| lang=ar | 30/30 |
| lang=en | 21/21 |
| lang=mixed | 3/3 |
| split=dev | 28/28 |
| split=held | 26/26 |

## Failures

| Case | Split | Lang | Expected | Got | Text |
|---|---|---|---|---|---|
