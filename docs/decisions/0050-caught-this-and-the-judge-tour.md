# 0050. "SPIDY caught this" and the guided tour

- **Status:** Accepted (12 Dec 2026). The user asked on 12 Dec 2026 to make SPIDY stand out from other entries ("think differently") and said "ok" to these two changes.
- **Phase:** 0 (competition, deadline 15 Dec 2026). Blueprint references: §5 (Compliance Desk planner), §10.4 (approval levels), ADR 0048 (judge demo).

## Context

- The planner already orders renewals across a family. A passport or health insurance comes before the visa it supports, the Emirates ID follows the visa, and a dependant's visa waits for the sponsor's. The app showed this only as "visa sponsored by" and one "Next" step per person, so Home looked like a reminder list.
- A step recorded one blocker (`blocked_by`). When Adam's visa waited for both his expired passport and Omar's visa, the passport was dropped, and so was the strongest example of the chain.
- Judges open the demo link cold and may not watch the video first.

## Decision

1. **Every blocker of a step.** `PlanStep.after` lists everything the step waits for: a document of the same person, or `sponsor:<name>` for the sponsor's visa. `blocked_by` is unchanged. The reason text now names every document gate ("Needs the passport step first.").
2. **"SPIDY caught this"** (`app/src/home/Caught.tsx`, `app/src/home/chain.ts`), on Home under the brief:
   - It is built in the app from `/overview` alone. No model is called, and the same documents always give the same chain.
   - The renewals that wait for each other are grouped. The group that crosses family members is shown, in numbered steps: things that can happen together share a step.
   - Up to three plain sentences say why. Sponsors come first, then gates, with the most urgent first. The routine "Emirates ID after the visa" is not said.
   - **Prepare {sponsor}'s renewals first** sends the same request as the Family card. The renewal pack is still an L3 proposal approved on the device. Nothing is paid or submitted.
   - It carries the "AI agent" tag (ADR 0049's labels).
3. **The guided tour** (`app/src/home/Tour.tsx`), only in the judge-demo build. The user asked on 14 Dec 2026 for a tour that explains every part of the project and is spoken.
   - It opens once per device, and again from **Tour** in the demo banner.
   - It has nine stops: welcome; today's brief; SPIDY caught this; approve, then it acts (it follows the approval and says where the pack is); SPIDY learns; Ask SPIDY (with a suggested question); family documents; the rest of the app (the menu and Arabic); safe by design.
   - Each stop says what the part is, how it works and what to try.
   - Each stop is read aloud with the device's own text-to-speech voice (`expo-speech`), in the UI language. There is no recording and no cloned voice (D-V2), and a speaker button turns the voice off.
   - On the web it scrolls the part into view and rings it until the next stop.
   - It points, explains and reads aloud only. Every action is still the person's own tap.
4. **Checks.** A planner test covers a step with two blockers. The web check `caught` covers the chain, the order, the approval and Arabic. The `demo` check walks all nine stops, checks that each is read aloud (by recording what the page asks the browser to say) and ringed, and checks that the voice can be turned off. The web checks' MOCK model proposes a renewal pack for "Sort out <name>'s renewals".

5. **The demo family, arranged for judges** (user, 13 Dec 2026: a realistic invented family with three clear stories). Most documents are fine: 6 of 16 need action, against 11 before. Lina's visa and Omar's car papers have months left. Adam's expired passport, his visa and Omar's visa, health insurance and Emirates ID make the one chain. Groceries reach 92% of their budget, so Money has something to say. The SPIDY learns history is unchanged. Everything is still invented and labelled synthetic.

## Consequences

- Judges see reasoning across the family first, and each part can be checked against the documents shown below it.
- The gate margins are SPIDY's planning policy, not official rules, as before (TECHNICAL_DECISIONS, Assumptions).
- The Arabic wording is a draft, like the rest of the Arabic.
