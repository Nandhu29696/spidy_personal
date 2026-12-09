# 0001: Design tokens are the source of truth for colour, type and spacing

- **Status:** Proposed (waits for Figma approval)
- **Date:** 10 Dec 2026
- **Phase:** D

## Context

The built theme is a hand-written object in `app/src/ui/theme.tsx`. Blueprint §19.2 lists contrast failures in it and the [MVP] tokens that fix them. Figma, the app and the contrast check all need the same values. Without a single source they will drift apart.

## Decision

1. **One token file.** `design/tokens.json`, in Tokens Studio JSON format, holds every colour, type style, spacing step, radius and size. Tokens Studio can load it into Figma.
2. **Allowed pairs are data.** `design/contrast-pairs.json` lists every allowed text/background pair and every forbidden one.
3. **A script checks them.** `design/scripts/check_contrast.py` recomputes WCAG 2.2 ratios for every pair. It fails when:
   - a pair misses its threshold;
   - a pair listed as forbidden actually passes;
   - a ratio quoted in blueprint §19.2 no longer recomputes.
4. **The app follows in Phase 0.** During the Phase 0 restyle, `theme.tsx` is updated to match the tokens. Generating it from the tokens is preferred, so a hand edit cannot drift. That choice is made in Phase 0.

## Consequences

- **Colour changes need data, not just a hex value.** A new colour must be added as a token with its use, and as allowed pairs. If not, the checker cannot vouch for it.
- **The import is untested.** The Tokens Studio format was chosen because the build prompt names it. The import into Figma has not been tried yet, because no Figma account was available.
- **CI can run the check.** The checker uses only the Python standard library, so it can run in CI from Phase 1 (gate "Every merge", §25.5).
