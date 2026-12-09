# Engine changes from the shared SPIDY repo

This project was copied on 9 Dec 2026 from the `Spidy` repo, branch `feat/compliance-desk`, commit `63448d6`. It is standalone now, and the `Spidy` repo is left unchanged.

**What changed in the copy:**
- **Product switch removed:** the `SPIDY_PRODUCT` setting is gone, and this code is Personal only. `/health` reports `"product": "personal"`.
- **Business code removed:**
  - the employee planner (`plan_for_employee`);
  - the demo company seed;
  - the employee draft-message branch;
  - `Company.kind`;
  - the mission console (`app/web`).
  - The family prompt is now the only prompt.
- **Tools removed:** the `weather` and `calculator` tools.
- **Tests:** `tests/test_compliance.py` was moved onto the Haddad family seed. The business planner unit tests were dropped; `test_personal_planner.py` covers the family planner.
- **Migrations:** one fresh `0001` initial schema (12 tables).
- **App:** the `@spidy/*` workspace packages are copied into `app/src/lib` and `app/src/ui`.
- **Left behind in Spidy:** the Flutter app, the avatar, voice enrolment and the wake word.

**Rule for fixes to the shared engine:** make the fix in one project, copy it to the other by hand, and record it below.

| Date | Change | Also applied to Business? |
|---|---|---|
