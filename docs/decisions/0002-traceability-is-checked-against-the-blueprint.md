# 0002: Traceability is checked mechanically against the blueprint

- **Status:** Accepted
- **Date:** 10 Dec 2026
- **Phase:** D

## Context

The build prompt requires a "complete, gap-free" build of the blueprint, and a gap report at the end of each phase. A hand-written checklist can silently leave items out. The blueprint is 880 KB, and the items it requires (screens, tables, endpoints, integrations) are spread across many sections.

## Decision

- **Extract from the source.** `docs/scripts/trace_check.py` extracts the required items directly from the blueprint's own tables and headings. It also reads the frame names in `design/FIGMA_SPEC.md`. The sources are:
  - §19 screens × 6 states, and §19.3 components;
  - §5 modules and the §5.13.1 matrix;
  - §16 workflows and §20 agents;
  - §12 tables, §14.10 endpoints and §15.2 integrations;
  - §25.5 gates and §29.2 tasks.
- **Check the matrix.** It then checks `TRACEABILITY.md`:
  - every item has a row with the expected ID;
  - "Done" rows have evidence;
  - "Deferred" rows name a target phase;
  - "N/A" rows give a reason.
- **One more status.** "Built" was added to the status set. It marks code that existed before this programme but does not yet meet the definition of done. This keeps "Done" reserved for items with full evidence.
- **Gap reports.** Each phase's gap report quotes the script's output.

## Consequences

- **Blueprint changes surface.** If the blueprint gains a table, endpoint or screen, the check fails until a row is added.
- **Phase assignments are labelled.** The phase assigned to each target table is this plan's Assumption, because §24 does not list tables per phase. Those rows say so.
- **The check depends on headings and columns.** It relies on the blueprint's heading and table formats. If a section is restructured, the extractor must be updated, and its `--list` output reviewed.
