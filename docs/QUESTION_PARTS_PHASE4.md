# Question Parts, Phase 4: every question type becomes parts, old papers go

Status (2026-11-29): approved. **Decisions:** (1) the 7 papers and 4 worksheets are **converted** to parts, not
deleted (the converter exists since Phase 1; the command is `convert_old_type_papers`, dry run first, then applied
with the user's approval given in chat); (2) server and app build released together; (3) counting helper and picture
names box carried over now; (4) written guide steps now, guide video and landing site later. Main plan: `docs/QUESTION_PARTS_PLAN.md`.
Earlier phases: `QUESTION_PARTS_PHASE1.md` (server), `PHASE2` (web editor), `PHASE3` (phone editor).

**Built 2026-11-30, uncommitted.** Steps 1-8 done; 390+ touched server tests, web and phone tests pass.
`convert_old_type_papers` written and tested (`examinations/test_convert_old_type_papers.py`). Dry run on Supabase
(read-only, 2026-11-30): **15** found (wider than the first count of 7 + 4, because papers made with the old wizard are
counted too): papers 29, 35, 36, 38, 39, 40, 41, 117 (school 1), 120 (school 2), 43, 44 (school 37); worksheets 1
(school 1), 5, 6, 7 (school 37). All drafts, none with student responses. Paper 117 first failed the check: an old
picture-choice question saved with no options. Fixed by giving every converted option list at least two empty choices
(`designs._two_at_least`, `partsDocument.twoAtLeast`, two new cases in `parts-from-old.json`, now 46). **Not applied
yet:** the live server runs pre-parts code and could not open converted papers, so `--apply` runs only after this
work is deployed, with the user's go-ahead.

## Goal
"Add question → Multiple choice" (and every other type) makes a question made of parts, on web and phone. The 20
types stay as the starting designs teachers already know, but every question is then edited with the parts editor.
Papers and worksheets still holding old-type questions are removed (user decision 1), after the user approves the
exact list. Done when no code path makes, edits or draws an old-type question, all tests pass, and the user has
checked one question of each type on web and phone.

## What is on Supabase today (read-only count, 2026-11-29)
| | Total | Old-type questions | How |
|---|---|---|---|
| Papers | 33 | **7** (all drafts, 2 schools) | 2 saved as old-type blocks, 5 from the old wizard (47 linked bank questions) |
| Worksheets | 7 | **4** (all drafts) | 1 saved as old-type blocks, 3 from the old wizard |

None of these papers has student responses (deleting a paper also deletes its responses, so this matters). The
question-bank questions stay; only their links to these papers go.

## How it works

### Server
- **Old-type blocks are turned into parts when they arrive** (`normalize_document`, using Phase 1's
  `designs.from_old_block`). This keeps phones with the current app working until they update (they still send old
  types), and catches anything else that still sends them (scan results, older bank questions).
- `document.version` becomes 2 (decided in Phase 1).
- The **scan** keeps its current prompt (Phase 7 changes it); its old-type answer is turned into parts the same way.
- **Old drawing and form code goes**: the per-type HTML and Word renderers in `text_blocks.py`, the old-type paths in
  `html_renderer`, `docx_renderer`, `answer_key` and `paper_document` (bank copy). Kept: `layouts.py` (built-in
  activity designs are drawn by it), the shared helpers in `text_blocks.py` the parts renderers use, and `BLOCK_TYPES`,
  which becomes the list of built-in designs (labels, picker groups, hints, bank question types) instead of a list of
  savable block types.
- **Converting old papers** (was: deleting; user changed decision 1): a management command `convert_old_type_papers` lists every paper and worksheet still holding
  old-type questions or old-wizard items: school, title, status, linked bank questions, student responses. It runs as
  a dry run by default. It refuses any paper with student responses unless told otherwise per paper. It deletes only
  with `--apply`, run after the user approves the list in chat.

### Shared helper (web and phone)
- `partsDocument.js` gets **`fromOldBlock`**, the JavaScript twin of the server's `from_old_block`, so the bank picker,
  the photo scan review and "start from a captured paper" put parts questions straight into the editor. A contract
  test checks the JavaScript and the Python give the same parts for every sample question.

## 1. Web app
- **Type picker**: a type's card makes a parts question from its design (the "Start from a question type" box goes:
  every card now does that). "Blank question" and "School designs" stay.
- **Question form**: `BlockForm` is used only for section headings; every question uses `PartsEditor`.
- **Bank picker, photo scan review, captured paper**: through `fromOldBlock`.
- **Structure step**: new rows and templates make parts questions from designs; rows show the design name.
- **Old-form helpers carried into the parts editor** (they were in the old forms and teachers used them):
  - **Counting helper** on a row of shapes: "1 to N, leave every k-th empty" fills the row (missing numbers).
  - **Picture names box** on numbered parts with a picture: type "apple, mango, star" to fill one part per picture
    (count and write, picture answers).
- Tests: the editor, type picker, Structure, bank picker and scan review test files updated for parts questions.

## 2. Mobile view (the website on a phone browser)
- The web Paper Builder on a narrow screen: the parts panel stacks under the preview (as the old form did), the
  outline buttons stay tappable (44 px), and the table editor scrolls sideways instead of widening the page.
- No list pages change, so the `cards/` system is not needed.
- Checked in the browser at phone width (375 px).

## 3. Mobile app
- Same changes as the web: the type picker sheet's type cards make parts questions; `BlockForm` only for headings;
  bank picker, scan review and captured paper through the shared `fromOldBlock`; Structure rows from designs; the
  counting helper and picture names box in `PartFields.tsx`.
- **Release**: the server change and the new app build go out together (as already planned for the "one APK"). The
  server turning old blocks into parts keeps the current app's saves working; the current app cannot edit a parts
  question (it shows "Choose a question"), so teachers should update the app the same day.
- Phone test list in `docs/MOBILE_QA.md` updated.

## 4. Docs
- `docs/QUESTION_PARTS_PLAN.md` (status), `docs/paper-contract/parts.md` (version 2; old types turned into parts on
  arrival), `docs/PAPER_BUILDER_V2_PLAN.md` (note that blocks are now parts).
- `docs/API_ENDPOINTS.md`: `paper-parts/` and `question-designs/` (added in Phases 1 and 2, not listed yet).
- `docs/FRONTEND_COMPONENTS.md`: the parts editor components.
- `docs/PHASE5_KNOWN_FAILURES.md`: the 4 stale worksheet tests fixed (they expect an empty new-worksheet document).

## 5. User guide
- `frontend/src/data/userGuide.json` section 6.10 "Question Paper Builder and Question Papers" (and the worksheet
  mentions): the written steps change from "fill the question's form" to "the parts list, tap a part to change it,
  Add part, Save design for the school".
- The guide video for 6.10 (`ch6-question-paper-builder-and-question-papers`) shows the old forms. It is **not
  re-recorded in this phase** (standing rule: no videos unless asked); it is listed as out of date in
  `docs/GUIDE_VIDEO_HOSTING.md` until the user asks for a new one.

## 6. Landing site
- `frontend/apps/educationai-landing-astro/src/content/landing.ts` mentions "AI Paper Builder". Recommended: **no
  change in Phase 4**; the honest headline ("photo of any paper → finished paper") comes with Aura in Phase 7. A
  one-line "build any question from parts" could go in now if the user wants it.

## Steps (each ends with its tests)
1. Server: turn old blocks into parts on arrival, version 2, scan output through it; existing server tests updated.
2. `fromOldBlock` in `partsDocument.js` + the JS/Python contract test; regenerate the phone copy.
3. Web: type picker, form switch, bank / scan / captured paper, Structure, counting helper, picture names box.
4. Phone: the same.
5. Remove the old renderer and form code (server, web, phone).
6. Docs and user guide text.
7. Browser checks (web at desktop and 375 px, phone web build) on the scratch servers: one question of each type.
8. `remove_old_type_papers` dry run on Supabase (read-only), list shown to the user; `--apply` only after approval.

## Questions for the user
1. **Old papers.** You decided to delete them; the 7 papers and 4 worksheets are all drafts with no student responses.
   Since the converter now exists (Phase 1), they could instead be turned into parts at no extra cost. Delete as
   decided, or convert?
2. **Release together.** Server change and the new app build go out the same day; until a phone updates, its app
   can save but cannot edit parts questions. Agree?
3. **Old-form helpers.** Carry the counting helper and the picture names box into the parts editor now (recommended),
   or later?
4. **Guide and landing site.** Update the written guide steps now, leave the guide video and the landing site until
   asked / Phase 7 (recommended). Agree?

## Old papers converted on Supabase (2026-12-07)
With the user's OK, after a backup (`C:\Users\hp\EducationAI-backups\2026-12-07-before-convert.json`, not in git): papers
39, 40, 41, 43, 44, 117 and worksheets 1 and 7, each undone automatically if its total, question links or the bank count
changed. **Left as they are:** papers 29, 35, 36, 38 (headings only, no questions: converting sets their totals to 0) and
test-school worksheets 5 and 6 (they share question 173, so each would add a copy of it to the bank). They still open
converted in the editor. `--apply` as it stands would change these six, so do not run it without fixing that.
One loss: test-school question 171 (short answer) kept its answer in `correct_answer`, which the save path clears (restored the same day).
