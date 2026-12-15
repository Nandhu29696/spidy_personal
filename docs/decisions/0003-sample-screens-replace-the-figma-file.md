# 0003. Sample screen images replace the Figma file

- **Status:** Accepted (user decision, 10 Dec 2026)
- **Phase:** D

## Context

The build prompt asks for a Figma file (Phase D3) and for the user to approve it before any feature code. No Figma tool was connected. On 10 Dec 2026 the user said: "No need figma, just create some sample screens img".

## Decision

- No Figma file is made.
- Eight sample screens are drawn as HTML in `design/screens/src/`, using the colours, type and spacing from `design/tokens.json` and the copy and demo data from `design/FIGMA_SPEC.md`. `design/scripts/render_screens.py` turns them into PNG files in `design/screens/` with headless Chrome or Edge.
- The user approves these images in place of the Figma file. The approval is recorded in `design/README.md`.
- `design/FIGMA_SPEC.md` stays the design spec for all 18 screens and their states. Screens without a sample image are built in code straight from it.
- In `TRACEABILITY.md`, the 9 frames that have an image are In progress until approval. The other 231 frame rows are N/A, with this decision as the reason.

## Consequences

- There is no clickable prototype. The 9 flows in `FIGMA_SPEC.md` §7 are checked in the running app instead.
- Design review of the other 231 states happens in code review and on the phone, against the spec.
- The sample screens are HTML, not React Native. They show the intended look; the app must still be restyled to match in Phase 0.
- If a Figma file is wanted later, `design/README.md` still has the build steps.
