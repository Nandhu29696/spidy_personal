# SPIDY Personal design

## Approval record

| Item | Value |
|---|---|
| Figma file | **Not created yet.** No Figma tool was connected in the session of 10 Dec 2026 |
| Figma link | none |
| Approved by | not approved |
| Approval date | not approved |
| Arabic copy reviewed by a native speaker | no |

**Phase 0 UI work does not start until this table has a link and an approval date.**

## What is here

| File | What it is |
|---|---|
| `tokens.json` | Design tokens from blueprint §19.2, in Tokens Studio JSON format. It has three token sets (`core`, `type-latin`, `type-arabic`) and two themes, "English (LTR)" and "Arabic (RTL)" |
| `contrast-pairs.json` | The only text and background pairs the design may use, plus the forbidden ones |
| `scripts/check_contrast.py` | Recomputes WCAG 2.2 contrast for every pair and fails loudly. Run it with `python design/scripts/check_contrast.py`; add `--markdown` for a table to paste into Figma |
| `FIGMA_SPEC.md` | The build spec: pages, frames, components, all 18 screens with their states and copy, and the flows |
| `DESIGN_DECISIONS.md` | Every change from the built app, and every choice the blueprint leaves open |

## How to build the Figma file

These steps are for the person building the file. A Figma tool connected in a later session could follow the same steps. Before relying on such a tool, check that it can create and edit frames, not only read them.

1. **Prepare.**
   - Install the fonts Roboto, Roboto Mono and Noto Sans Arabic. All three are free from Google Fonts.
   - In Figma, install the **Tokens Studio for Figma** plugin.
2. **Create the file** "SPIDY Personal: Product design", with the seven pages listed in `FIGMA_SPEC.md` §1, in that order.
3. **Import the tokens.**
   - In Tokens Studio, load `design/tokens.json` as a local JSON file. Check that it shows the three sets and the two themes.
   - Use the plugin's export to create Figma styles or variables, for both themes. Name the text styles `Latin/<style>` and `Arabic/<style>`.
   - Check that the colour and text styles appear in the file's local styles.
   - **This import has not been tested**, because no Figma account was available in the session. If the plugin rejects the file, note the error, and the token file will be adjusted.
4. **Build the Foundations page** as described in `FIGMA_SPEC.md` §2. Paste in the table from `python design/scripts/check_contrast.py --markdown`.
5. **Build the Components page** (`FIGMA_SPEC.md` §4, C01 to C29).
   - Use auto layout, bind every colour and text style to a token, and add `State=Focus` variants.
   - Give every control the 44 × 44 `_target` check.
6. **Build the screens:**
   1. Mobile (`M/…`), screen by screen, following §6 and the demo data in §5.
   2. Then web (`W/…`) and the 768 checks (`T/…`).
   3. Then the Arabic RTL set (`AR/…`, `ARW/…`), following §3.2.
   - Name every frame exactly as the spec does.
7. **Build the Flows page** (§7): the core demo first, then the 8 workflows.
8. **Run the checklist** in `FIGMA_SPEC.md` §8.
9. **Record the frame links.**
   - In Figma, copy the link to each frame.
   - Paste each link into the Evidence column of its row in `TRACEABILITY.md`: the `FRM-…` rows, and the `SCR-…` rows that name the frame.
   - Run `python docs/scripts/trace_check.py`.
10. **Get it reviewed.**
    - Ask a native Arabic speaker to review the Arabic frames.
    - Share the file link for approval.
    - Fill in the approval record above.
