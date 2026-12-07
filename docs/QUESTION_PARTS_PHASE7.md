# Question Parts, Phase 7: photo to paper (the scan returns parts)

Status (2026-12-06): **approved with the six recommended answers** (test run on Gemini allowed, up to 3 runs; Groq
fallback stays on the old prompt; `PAPER_SCAN_SHAPE` switch; no Aura chat scan in this phase; automatic "no edit"
judging plus the side-by-side page; library beats crop until run 1 says otherwise). **All three batches built (uncommitted): 86% of scanned questions need no edit, about 7,800 tokens a page.** Main plan: `docs/QUESTION_PARTS_PLAN.md`
(Phase 7 and user decision 7). Earlier phases: `QUESTION_PARTS_PHASE1..6.md`.

## Goal
A teacher photographs a paper and gets questions **made of parts**, with every picture filled in from the same single
AI call per page: a library picture, a picture the app draws (clock 3:00, abacus 245, Venn...), or a box cut from the
photo. The prompt is built from `PART_KINDS`, the makers and the library names, so it can never drift from the editor.

**Done when:** the scan runs on the parts test set (23 pages, TS01-TS35) and you get two numbers: the share of
questions that need no edit, and the tokens used per page.

## How the scan works today
- `backend/examinations/paper_scan_blocks.py` builds one prompt from the **old block types** (`registry.BLOCK_TYPES`),
  the library names and Google Vision's text of the page, and sends the photo to Gemini (fallback Groq Qwen).
- The reply is cleaned (`clean_block`), pictures are resolved by `_PictureResolver` (library name, maker, or a crop
  saved as a school upload) and pages are joined (`merge_pages`).
- The editors turn the old blocks into parts when the teacher accepts them (Phase 4), so anything the old types cannot
  hold (Venn, crossword, label the picture, sort into groups...) is lost or squeezed into the nearest old type.
- Size today: the prompt is about 12,400 characters (about 3,100 tokens) before Vision's text; library names are
  4,700 of those. Gemini's token use is not recorded (Groq's is).

## What changes

### 1. A prompt made from the parts list (`paper_scan_parts.py`, new)
- **Part catalogue, short form:** one line per kind, written from `PART_KINDS` (name, what it is for, fields with
  their choices and limits). The full served list is 47,000 characters; the short form aims at about 8,000, by
  leaving out labels, help texts and the common fields (align, width, optional).
- **Designs as examples:** the 49 built-in designs (20 old types + 29 parts-only) are listed by name with their one-line
  hint, and about 8 of them get a tiny JSON example (choose an option, match the columns, count and write, fill in
  the blanks, label the picture, sort into groups, column sums, Venn). These teach the tree shape far better than
  rules, for few tokens.
- **Makers:** each maker with its fields (`{"make": "clock", "time": "3:30"}`...).
- **Library names:** as today.
- **Rules kept from today's prompt:** no invented questions, titles without numbers or marks, numbering style,
  OR choices, maths as `$...$`, answers only when printed, Urdu read right to left and never translated, Vision's
  text trusted for wording.
- **Pictures, one call (decision 7):** wherever a field is a picture, the model gives a library name, a maker, or
  `{"crop": [ymin, xmin, ymax, xmax], "label": "..."}`. No second AI call for pictures. The resolver already handles
  all three; it is taught to find pictures anywhere in a parts tree (entries, legend rows, pointers' picture, graph
  picture, start / end pictures).

### 2. Cleaning a parts reply (`clean_parts_block`)
- Each question becomes a `custom` block. Unknown kinds or fields are dropped **with a note** ("a 'spinner' part was
  left out") instead of losing the whole question; ids are added (`normalize_parts`); `$...$` becomes equation HTML in
  text fields, as today.
- The lenient check (`validate_parts_block` with still-to-fill) runs: gaps are fine (the editor shows them), real
  errors drop only the broken part, with a note.
- `merge_pages`: a numbered list cut by a page break joins up, as text blocks do today.
- `design` is set when the reply names one, so the editor's question list says "Venn diagram", not "Own design".

### 3. Safety switch and fallback
- New setting `PAPER_SCAN_SHAPE` = `parts` (default) or `blocks` (today's prompt). If the parts scan is worse on real
  papers, the server goes back to the old prompt with one setting, no deploy.
- The Groq Qwen fallback keeps the **old block prompt** (question 2): its free plan stops at 1,000 output tokens, and a
  parts reply is longer. Its old blocks still become parts in the editor, as today.
- Gemini's token use (`usageMetadata`) is recorded like Groq's, and each scan result carries
  `usage: {prompt_tokens, output_tokens}`.

### 4. The test-set run (`manage.py scan_test_set`, new)
- Reads the 23 page images in `docs/paper-builder-v2-samples/parts-test-set/` from disk (no upload), runs the scan,
  and compares each question with the expected fixture in `parts-fixtures.json` (TS01-TS35).
- **Never writes anywhere:** cut-out pictures stay in memory for the report, nothing goes to Supabase storage or the
  database. It needs `GEMINI_API_KEY` from `backend/.env` and calls Gemini (question 1).
- **"Needs no edit"** (question 5): same part tree (kinds, nesting, counts), the same text (spaces, case and numbering
  ignored), the same answers where the paper prints them, and every picture present (the library name the fixture
  uses, any other library name for the same thing, or a crop where the fixture has a picture). Layout-only settings
  (size, align, per row) do not count. Each question gets **no edit / small edit / redo**.
- **Report:** a page in the scratch folder with each test question side by side (expected and scanned, both drawn by
  the real renderer), the three-way result, the notes, and the tokens per page. Totals at the top: the share needing
  no edit, the share needing a small edit, and average / most tokens per page.
- At most **3 runs**: the first, then up to two prompt fixes for what it gets wrong. Each run's numbers are kept in
  this doc.

## 1. Web app
- `BlockScanReview.jsx`: questions in the review list are named with `partsBlockSummary` ("Venn diagram", "Match the
  columns, 5 parts"); the picture count line stays (library / cut out / not found); notes as today. Accepting adds the
  custom blocks as they are (no conversion step for them).
- The "From a photo of a paper" button and the multi-page capture stay the same. Works for papers and worksheets.

## 2. Mobile view (the website on a phone browser)
- The review screen checked at 375 px with a long scan (12+ questions): names wrap, no sideways scroll. No list page
  changes, so no card-system work.

## 3. Mobile app
- `mobile/components/content/blocks/BlockScanReview.tsx`: the same naming from the shared `partsDocument`.
- Needs the next app build. An app from before Phase 3 cannot edit parts questions at all; the deploy plan already
  ships the server and a new APK together, so nothing extra.

## 4. Docs
- `docs/paper-contract/parts.md`: a "Scan reply" section (the shape the model returns, picture forms).
- `parts-test-set/README.md`: how to run `scan_test_set` and the results of each run.
- `CURRICULUM_LESSONPLAN_QBANK_PAPERBUILDER_TECHNICAL_REFERENCE.md` and `PAPER_BUILDER_V2_PLAN.md`: the new prompt,
  the switch, the fallback; `ENV_AND_DEPLOYMENT.md`: `PAPER_SCAN_SHAPE`.
- `QUESTION_PARTS_PLAN.md` status.

## 5. User guide
- `userGuide.json` 6.10, step 4 ("Fill questions..."): one sentence that a photo now brings back diagrams, puzzles,
  labelled pictures and activities as they are, ready to edit. No video (no recording unless asked).

## 6. Landing site
Not in this phase. The "Build any question" feature page proposed after Phase 6 can add "from a photo" once the test-set
numbers are in.

## Steps (three batches; each ends with its tests and stops for your check)
1. **Batch 7a, server:** the parts prompt, `clean_parts_block`, pictures anywhere in the tree, page joining, the
   switch, Gemini token use. Tests with saved model replies (no AI call): every part kind and all three picture forms
   come back clean, unknown kinds become notes, Urdu stays right to left, the prompt stays under its size budget and
   names every kind and maker.
2. **Batch 7b, the test-set run:** `scan_test_set`, then run 1 on the 23 pages with Gemini, the report to you, up to
   two prompt fixes and reruns. You get the two numbers and the side-by-side page.
3. **Batch 7c, review screens and docs:** web and phone review naming, 375 px check, the docs and guide sentence;
   then the full test suite.

Tests, new and touched files only: `test_paper_scan_parts.py` (new), `test_paper_scan_blocks.py` (switch and fallback),
web `BlockScanReview` test, phone `partsForm.test.ts`.

## Risks
- **Longer replies:** a parts tree is wordier than an old block, so output tokens per page will rise (likely 1.5-2x).
  The test run measures it; the design examples keep replies short.
- **Wrong library guesses:** decision 7 says to measure. The report counts library picks that were wrong; if they are
  common, the rule becomes "crop unless it is a maker" (question 6).
- **Gemini changes:** a model update can move the numbers; the switch keeps the old prompt one setting away.
- **Handwritten pages** (pages 20-22) read worse than printed ones; the report shows them separately.

## Questions for the user
1. **Test run:** may I send the 23 test-set pages to Gemini with the key in `backend/.env`, for up to 3 runs (about 70
   calls)? They are 19 Focus papers and 4 photo scans, plus your own photo (page 01); the README says their name lines
   are blank. Nothing is saved to Supabase.
2. **Fallback:** keep Groq Qwen as the fallback on the old block prompt (recommended: its free plan cannot fit a parts
   reply), or drop the fallback?
3. **Switch:** add `PAPER_SCAN_SHAPE` with `parts` as the default and the old prompt kept for one release
   (recommended), or remove the old prompt now?
4. **Aura from chat:** the main plan said Aura gets a tool to run the scan from chat, but Aura's chat cannot take a
   photo today. Leave it out of Phase 7 and plan it later with photo upload in chat (recommended), or add it here?
5. **"Needs no edit":** judged automatically as described above, with the side-by-side page for you to check the
   doubtful ones (recommended)?
6. **Pictures:** keep "a library picture beats a crop" for now and decide after run 1 from the numbers (recommended),
   or switch to "crop unless it is a maker" from the start?

## Batch 7a: built (2026-12-06, uncommitted)
- **New `paper_scan_parts.py`:** the prompt (short part catalogue from `PART_KINDS`, the makers with their fields,
  the 29 parts-only design names, 7 small made-up examples, the library names and today's rules) and the cleaner. The
  prompt is about 18,700 characters (about 4,700 tokens) before the OCR text, against 12,400 for the old one; a test
  keeps it under 22,000 and checks that no test-set question appears in it.
- **Cleaning:** each part is rebuilt from its kind's fields (choices matched in any case, numbers from text, list
  items keyed by template part id, layouts to 3 deep, table cells, columns, sections). Unknown kinds and fields are
  dropped with a note; a part that fails the check on its own is left out with a note while the rest of the question
  stays; a question with only a title becomes a section heading. Pictures are resolved anywhere in the tree (list
  items, options, entries, rows, pointers' picture), so library names, makers and crops all work as before.
- **`paper_scan_blocks.py`:** one reply may mix old blocks and parts questions (each is cleaned its own way), the
  prompt follows the provider (`prompt_shape`: Gemini uses `PAPER_SCAN_SHAPE`, Groq always the old blocks), each
  result carries `shape` and `usage` (prompt and output tokens, now also for Gemini), and `merge_pages` joins a
  numbered list cut by a page break. New setting `PAPER_SCAN_SHAPE` in `settings.py` and `.env.example`.
- **Tests:** new `test_paper_scan_parts.py` (52: prompt contents and size, coercion, pictures in the tree, notes,
  designs, a broken part, mixed replies, the switch, the Groq fallback, tokens, page joining, and every one of the 51
  test-set and sample questions sent back as a reply cleans to the same shape and is complete). The 59 old scan tests
  still pass.

## Batch 7b: run 1 (2026-12-06)
**Tool:** `manage.py scan_test_set --out <folder>` (also `--fake`: the expected answers as replies, no AI, to check
the tool itself: 20 of 20 "no edit"; and `--replies <folder>`: re-clean saved replies, no AI). Run with
`config.settings_test` (local SQLite), Gemini `gemini-3.8-flash`, no Google Vision (it needs a web address), nothing
stored. Report: page photo beside everything the scan read, then each test-set question against its expected answer.

**Found about the measure:** `parts-fixtures.json` has expected answers for only 20 of the 35 test-set questions, and
those were written in Phase 0 as shapes, often shortened (TS20 has 3 statements where the page has 5; TS28 3 rows of 7).
So the automatic score (20% "no edit") marks right scans wrong. The real measure is the photo: each scanned question
judged by eye against its page.

**Run 1, judged against the photos (45 questions read on 23 pages, headings not counted):**
| | Questions | Share |
|---|---|---|
| No edit | 33 | 73% |
| Small edit | 11 | 24% |
| Redo | 1 | 2% |

After the cleaner fixes below (re-cleaned from the saved replies, no new AI call): **36 no edit (80%), 8 small edit
(18%), 1 redo (2%).**

**Tokens per page:** 7,623 on average (6,883 prompt, photo included, + 741 output), 8,518 at most. Gemini's tokens were
not recorded before Phase 7, so there is no old-prompt number from the same run; the parts prompt text is about 1,600
tokens longer than the old one.

**What needed edits:**
- Library pictures: 21 used, about 9 wrong (a ball as an insect, a crocodile as a dinosaur, the wrong boy for "label
  the body", so its 10 pointers were wrong: the one redo). Crops: 17, all of the right drawing (dark on the handwritten
  photos). This is decision 6's question.
- Small layout misses: circles instead of eggs (page 4), boxed options where the paper prints tick boxes (page 12),
  "circle the answer" kept as text with "/" (page 14), 8 pencils for 9 (page 2), two pictures guessed on the rotated
  handwritten page (page 22).

**Fixed in the cleaner during 7b (tests in `test_paper_scan_parts.py` `TestFoundInRunOne`):** a heading sent without a
"parts" key was dropped; one bad setting (a column width) dropped a whole matching table (now only the setting goes);
part settings ("kind": "table") and the English school name made Urdu pages left to right (now the questions decide);
LaTeX signs written without `$` (`\times`, `\div`, `360^\circ`, `10^{\text{th}}`) printed as code (now ×, ÷, °, th).

**Found outside the scan:** a full-width answer line inside a row printed as nothing (the row's cell had no width);
fixed for run 2 with the user's OK (`parts_html._cell` gives it the rest of the row).

## Batch 7b: run 2 (2026-12-06), the result
**Changes for run 2 (user's OK):**
- **Pictures crop-first** (decision 6, from run 1's numbers): the prompt asks for a box around every printed drawing,
  a maker for clocks, coins and the like, and a library name only when the paper names a thing without drawing it; the
  resolver cuts the box first and falls back to the library. New setting `PAPER_SCAN_PICTURES` = `crop` (default) or
  `library` (the old rule).
- **Prompt hints:** copy shapes as printed (eggs), tick-box / boxed / inline option styles ("big / small" becomes
  options, never "/" in the text), count pictures exactly.
- **Answer line in a row:** fixed in the renderer (above).
- **Found in run 2 and fixed in the cleaner:** grid cells numbered from 0 ("0,0") dropped both number grids on page 9;
  they are now moved to 1 ("1,1"), and the prompt says cells count from 1.

**Run 2, judged against the photos (44 questions read; page 12's two long questions came back as one):**
| | Run 1 (after its fixes) | Run 2 |
|---|---|---|
| No edit | 36 (80%) | **40 (91%)** |
| Small edit | 8 (18%) | 4 (9%) |
| Redo | 1 (2%) | **0** |

Pictures: 37 cut from the photos, 0 library guesses, 0 missing. Pages whose question shapes did not change from run 1
keep run 1's verdicts; the changed pages (1, 2, 3, 4, 7, 9, 12, 13, 14, 20, 21, 22) were checked again against the photo
or the reply. The 4 small edits: 8 pencils counted for 9 (page 2), label-the-body pointers to nudge (page 7, was the
redo), dark crops on the handwritten page 20, picture crops on the rotated handwritten page 22.

**Tokens per page:** 7,811 on average (7,036 prompt, photo included, + 776 output), 8,327 at most.

**Stopped after 2 of the 3 allowed runs:** what is left is counting on a crowded row and photos of handwriting, which a
prompt change will not fix; a third run would cost about 180,000 tokens for little.

**How to repeat:** `DJANGO_SETTINGS_MODULE=config.settings_test python manage.py scan_test_set --out <folder> --label
<name>` (needs `GEMINI_API_KEY`); reports (`<label>.html`, page photo beside the scan) and saved replies stay in that
folder; `--replies <folder>/replies` re-cleans a run with no AI call.

## Correction to the 7b numbers (2026-12-07)
Run 2's 91% was too high: some pages were carried over or judged from the reply. Every run 2 page except page 11 was
looked at again beside its photo, with the final cleaner:

| | Run 1 (after its fixes) | Run 2, as first reported | **Run 2, checked** |
|---|---|---|---|
| No edit | 36 of 45 (80%) | 40 of 44 (91%) | **37 of 44 (84%)** |
| Small edit | 8 (18%) | 4 (9%) | **6 (14%)** |
| Redo | 1 (2%) | 0 | **1 (2%)** |

- **Redo, page 7 (label the body):** the picture is right now, but most pointers miss it. The model gives a place in % of
  the drawing; the editor measures % of the wider box the drawing sits in. Not fixed (needs the user's OK): work out the
  drawing's place in the box in the cleaner. No AI call needed.
- **Small edits:** page 2 (the answer box is pushed off a row of 7 or 8 pictures), page 9 (column sums under each other,
  not side by side), page 20 (both questions: dark crops from a dark photo), page 21 (a second "=" after letters to
  join), page 22 (crops of faint pencil drawings).
- Page 2's pencils were right: the page has 8, as the scan said.
- **Maths signs were never a problem:** in both runs the model wrote `$\times$` properly. The report does not load the
  maths script that the editor and prints use, so it showed the code. The bare-sign clean-up stays as a safety net.

## Batch 7c: built (2026-12-07, uncommitted)
- **Review screens (web and phone):** a question made of parts is named by its design ("Multiple choice · 5 parts"),
  else by what it is made of ("Table"), instead of "custom" (`partsDocument.scannedLabel`).
- **Two faults in 7a, found and fixed here:**
  - A scanned question had no `design` unless the model named one, so the question bank would have filed a whole
    multiple-choice question as one activity. `paper_scan_parts.infer_design` now works it out from the parts.
  - Scanned numbered parts had no item keys, which a save needs to match each part to its bank question (else it could
    be added again). `toPartsBlocks` now adds them, on web and phone.
- **Checked on the scratch app:** six real run 2 pages loaded as one scan; review at 375 px (18 rows, no sideways
  scroll); accepted; saved twice. The bank got 43 questions (26 fill in the blank, 10 MCQ, 2 short, 1 matching,
  4 activities) and the second save added none.
- **Still filed as one activity:** true / false with boxes to write T or F, a single choice question that is not a
  numbered list, and tables.

## Pointer fix (2026-12-07)
`paper_scan_parts.place_pointers` turns the model's "% of the drawing" into the editor's "% of the box", from the crop's
(or library picture's) shape. Checked on run 2's saved replies: page 7's pointers now land on the boy, so it needs no
edit; page 8's plant is closer too, and page 11 (not seen before) matches. **Final: 38 of 44 need no edit (86%), 6 a
small edit, 0 redo.**
