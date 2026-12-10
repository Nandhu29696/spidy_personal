# 0004. SPIDY Night brand theme

- **Status:** Accepted (user direction, 10 Dec 2026). The sample screens still need the user's approval.
- **Phase:** D

## Context

The first sample screens used the blueprint §19.2 palette: light, cream and teal, close to the built app. The user's feedback was "change theme and style, we should win the competition not just a member". The design has to stand out in a competition demo without breaking the accessibility, honesty and safety rules.

## Decision

- Add a token set `brand` to `design/tokens.json`, named **SPIDY Night**, with two Tokens Studio themes: "SPIDY Night (EN)" and "SPIDY Night (AR)".
- **Look:**
  - a dark ink-teal base;
  - mint for SPIDY and primary actions;
  - Dubai gold for highlights;
  - violet only for AI reasoning;
  - an 8-point-star (mashrabiya) line pattern on hero cards.
- **Type:** Plus Jakarta Sans (Latin), IBM Plex Sans Arabic and JetBrains Mono, all SIL OFL 1.1 and bundled with the app.
- **Every colour pair is listed** in `design/contrast-pairs-brand.json` and checked by `design/scripts/check_contrast.py`, which now checks both palettes. Text pairs need 4.5:1 and non-text pairs 3:1. A deliberately bad `muted` value makes it exit 1.
- **The `core` palette stays** in the file. The blueprint ratio cross-check still runs against it.
- **New data visuals are drawn only from real planner output:**
  - the readiness ring;
  - the 90-day timeline;
  - the colour strip beside the fingerprint.

## Consequences

- The app restyle in Phase 0 targets `brand`, not `core`. `app/src/ui/theme.tsx` gets the brand values.
- Status colours change shade (for example, expired becomes #FF6B81). Every status keeps its text label, so colour is never the only cue.
- The blueprint §19.2 palette no longer matches the app. This is a recorded, user-directed deviation (DD-29), not a gap.
- A light variant of SPIDY Night is not designed yet. If the judges or the user want a light mode, it needs its own pair list.
