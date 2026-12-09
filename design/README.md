# SPIDY Personal design

## Approval record

| Item | Value |
|---|---|
| Figma file | **Waived by the user on 10 Dec 2026** ("No need figma, just create some sample screens img"). No Figma file exists |
| Stand-in for the Figma file | 8 sample screen images in `design/screens/` (see below), rendered from HTML that uses `tokens.json` and the copy in `FIGMA_SPEC.md` |
| Sample screens approved by | not approved yet |
| Approval date | not approved yet |
| Arabic copy reviewed by a native speaker | no |

**Phase 0 UI work starts once the user approves the sample screens and this table has an approval date.** `FIGMA_SPEC.md` stays the full design spec: the sample screens cover 8 of its 240 frames, and the rest are built in code straight from the spec.

## Sample screens

| Image | Frame in `FIGMA_SPEC.md` | What it shows |
|---|---|---|
| `screens/01-home.png` | `M/05 Home/Default` | Brief, today strip, budget glance, L3 approval card, Ask SPIDY, family documents, trust note, bottom NavBar |
| `screens/02-chat.png` | `M/06 Chat/Thread-Approval` and `Thread-Refusal` | A renewal proposal with an inline L3 card, then a payment refusal with a DubaiNow hand-off |
| `screens/03-documents.png` | `M/15 Documents/Default` | All three members' documents with planner status, the next step, and Lina's sponsor block |
| `screens/04-approval.png` | `M/16 Approval/L3-Review` | The ApprovalSheet: payload, SHA-256 fingerprint, expiry, device signing |
| `screens/05-tasks.png` | `M/11 Tasks/Default` | My tasks, SPIDY-added tasks, shopping list |
| `screens/06-finance.png` | `M/12 Finance/Default` | Month totals, category bars, insight, DEWA hand-off (no pay button) |
| `screens/07-home-arabic.png` | `AR/05 Home/Default` | The Home screen in Arabic, right to left. **The Arabic is a draft and needs a native speaker's review** |
| `screens/08-home-web.png` | `W/05 Home/Default` | The web layout: side rail, two columns, live trace |

- **Regenerate the images** after changing the HTML in `screens/src/`: `python design/scripts/render_screens.py`. It needs Pillow and an installed Chrome or Edge, and loads fonts and icons from Google Fonts.
- **All data is synthetic.** Document statuses come from the built planner's output for the Haddad seed. Finance, tasks, calendar and the fingerprint are illustrative.
- **The approval card's fingerprint is made up** (64 hex characters). It is not the hash of a real payload.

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
