# Question Parts, Phase 6: Wave 3 parts (broader K-12)

Status (2026-12-02): **approved by the user with the six recommended answers** (three batches; the app places puzzle
words with Shuffle; Urdu puzzles allowed, letters isolated; app-drawn rupee coins and notes; bar / pictograph / dot plot /
grid graphs now; dot-to-dot from a fixed outline list). **All three batches built 2026-12-02, uncommitted** (see the end). Main plan: `docs/QUESTION_PARTS_PLAN.md`
(catalogue IDs C/A/D/M/Z used below). Phase 5 (`QUESTION_PARTS_PHASE5.md`) is the pattern this phase follows.

## Goal
Each Wave 3 part has at least one sample question that can be built on web and on phone, prints to HTML and Word,
and gives a correct answer key, in English and Urdu. Each part arrives on server, web and phone together.

The Focus test set needs none of these parts (`parts-test-set/README.md`: "none needs Wave 3"), so this phase adds
its own sample questions, **TW01-TW16**, written from common K-12 worksheet styles (one or two per part). They go in
`parts-fixtures.json` next to the TS questions, so server, web and phone tests all use them.

## What Wave 3 adds

### New part kinds (11)
| ID | Kind | What a teacher sets | Prints as | Word | Answer key |
|---|---|---|---|---|---|
| C4 | `legend` | Rows of picture + "= text" (e.g. 🍎 = 2 apples), frame on/off | A small key box | Editable table, pictures as pictures | — |
| A11 | `cut_strip` | Pieces (text or picture, 2-8), paste boxes (count, labels), where each piece goes | Pieces in a dashed strip with a scissors mark, then empty "paste here" boxes | Editable table (dashed borders), pictures as pictures | Piece for each box |
| D4 | `venn` | 2 or 3 circles with labels, items (text) and the region each belongs in, "items inside" or "items to sort below" | Overlapping circles; items printed in their regions, or listed under to sort | Picture | Items per region |
| D5 | `flow` | Boxes (2-8) with text or blank, layout line / down / cycle, arrow labels optional | Boxes joined by arrows (water cycle, food chain, steps) | Picture | The blank boxes |
| D6 | `timeline` | Start and end, marks (date + event, either can be blank), direction | A line with ticks, dates above, events below | Picture | The blank dates / events |
| D7 | `mind_map` | Centre text, branches (2-8), each with up to 3 sub-items, any can be blank | Centre bubble with branches | Picture | The blank branches |
| M4 | `number_bond` | Whole and 2-3 parts, any one blank, layout across / down; answer worked out | Joined circles | Picture | The missing number |
| M5 | `bar_model` | Total, parts (2-6) with value or label, one "?"; answer worked out | A long bar split into labelled pieces, the total bracketed | Picture | The "?" value |
| M6 | `graph` | Style: bar / pictograph / dot plot / empty grid; categories and values; which bars are given and which the child draws; axis titles, scale step; pictograph uses a `legend` picture | Axes with labels and the given bars, or a pictograph table | Picture | The values to draw |
| C7 | `word_search` | Words (up to 15), grid size (6-15), directions (across, down, diagonal; backwards on/off), language | Letter grid with the word list beside it | Picture grid, word list editable | The grid with the words ringed |
| Z1 | `crossword` | Words with clues (up to 15); the app places them | Numbered grid with empty cells, Across / Down clues | Picture grid, clues editable | The filled grid |

All new kinds go in the "Diagrams and maths" picker group, except `legend` (Text and pictures), `cut_strip` (Answer
spaces) and two new ones: **"Puzzles"** for `word_search` and `crossword`.

### New makers (4, pictures drawn by code, `makers.py`)
- **maze**: size (5-15 squares), start and end labels or pictures, a seed so the same maze prints every time; "show
  the way" for the answer key.
- **dot_to_dot**: one of about 12 outlines drawn for the app (star, fish, house, boat, cat, tree, apple, kite, car,
  butterfly, heart, umbrella), numbered dots, count step (1s, 2s, 5s, 10s), start number.
- **angle**: degrees (0-360), arm labels, arc on/off, protractor under it on/off.
- **coins_notes**: Pakistani rupee coins (1, 2, 5, 10) and notes (10, 20, 50, 100, 500, 1000) drawn simply by the app
  as round coins and coloured notes with the value written on them, how many of each; no real money images.

### New built-in designs (presets, one per new kind)
Venn sort, Flow / cycle, Timeline, Mind map, Number bonds, Bar model, Read the graph, Draw the graph, Pictograph,
Word search, Crossword, Cut and paste. They appear under "More designs", as in Phase 5.

## How it works

### Server (`backend/examinations/paper_blocks/`)
- `parts.py`: the 11 kinds in `PART_KINDS` (fields, limits, defaults, content flags, still-to-fill checks), the new
  "Puzzles" group, and `ANSWER_KINDS` / `DRAWN_KINDS` updated.
- `parts_scenes.py`: scenes for venn, flow, timeline, mind map, number bond, bar model, graph, word search and
  crossword, reusing `scene.py` (SVG on the page, PNG in Word). Urdu uses `mirrored()`, except number bonds, bar
  models and graph axes, which stay left to right (`Scene.keep_ltr`, as for column sums).
- **Puzzle layout** (`parts_puzzles.py`, new): places crossword words and hides word-search words, with a fixed seed
  saved in the part, so a puzzle prints the same every time and only changes when the teacher presses "Shuffle".
  Words that cannot be placed are listed back to the editor ("2 words would not fit: …").
- `parts_html.py` / `parts_docx.py` / `parts_key.py`: the renderers and answer-key lines. Text stays editable in
  Word (legend, clues, word list, cut-strip pieces); grids and diagrams are pictures (decision 3).
- `makers.py`: maze, dot-to-dot, angle and coins and notes, listed by `makers_for_api`.
- `designs.py`: the 12 designs. `paper_document.py` bank sync: each new kind counts as one ACTIVITY question, as in
  Phase 5. No new bank types.
- `paper_scan_blocks.py`: the part list in the scan prompt grows by itself (it is built from `PART_KINDS`); Phase 7
  tunes the prompt.
- `GET paper-parts/` serves it all. **No migration, no new endpoint**: everything lives in the document JSON.

### Shared helper (`partsDocument.js`, generated phone copy)
Defaults for each new part, items still to fill, the worked answers (number bond, bar model), the Venn region list
for 2 or 3 circles, and the graph's "given / to draw" helpers. No imports, as required for the phone copy.

## 1. Web app (`frontend/src/pages/examinations/blocks/`)
- Most settings come from `PART_KINDS` through the existing `FieldInput` / `PartFields` path, so the plain fields need
  no new code.
- New or reused editors in `PartFields.jsx`:
  - **Venn, flow, mind map, timeline, cut strip:** the Phase 5 `EntriesEditor` (a list of items, each with a region,
    a "leave blank" tick, or a box to go in).
  - **Graph:** a small data table (category, value, given / child draws) with the axis settings above it.
  - **Number bond, bar model:** number inputs with the worked answer shown, as `WorkedAnswer` does for sums.
  - **Word search, crossword:** a word list (with a clue for crosswords), a "Shuffle" button, and the list of words
    that did not fit.
- `PartPicker.jsx` shows the new group; "More designs" shows the 12 designs. Works in both the Paper Builder and the
  Worksheet Builder.
- Tests: `partsDocument.test.js` (helpers) and `PartsEditor.test.jsx` (graph table, word list with "did not fit").

## 2. Mobile view (the website on a phone browser)
- Each new editor checked at 375 px: the graph table and the word lists wrap to stacked rows; no sideways scroll.
- Previews come from the server's HTML, so the drawings look the same on a phone. No list pages change, so no card
  system work.

## 3. Mobile app (`mobile/components/content/blocks/`)
- The same editors in `PartFields.tsx` / `PartSettingsSheet.tsx`, built on the shared helper: `EntriesEditor` for
  the diagram items, a stacked graph data list, the worked-answer inputs and the puzzle word lists with Shuffle.
- The crossword grid is never typed in on the phone: the app places it, which keeps decision 5 (phone parity) simple.
- Needs the next app build; it can ship in the same build as Phases 0-5 and the gaps work if that has not gone out.
- Tests: `partsForm.test.ts`, plus `tsc`. Phone test list: `docs/MOBILE_QA.md`, new section 6s.

## 4. Docs
- `docs/paper-contract/parts.md`: schema and JSON examples for the 11 kinds and 4 makers.
- `parts-kinds.json` rewritten from the server; `parts-fixtures.json` gets TW01-TW16; `parts-test-set/README.md`
  explains the TW questions.
- `QUESTION_PARTS_PLAN.md` status, `API_ENDPOINTS.md` (`paper-parts`), `FRONTEND_COMPONENTS.md` (new editors),
  `CURRICULUM_LESSONPLAN_QBANK_PAPERBUILDER_TECHNICAL_REFERENCE.md` (one paragraph on puzzles and diagrams).

## 5. User guide
- `frontend/src/data/userGuide.json`, section 6.10: three short steps: "Make a Venn diagram or flow chart",
  "Draw or read a graph", "Make a crossword or word search".
- Guide videos: no recording (no video unless asked). Video 6.10 stays marked out of date in
  `GUIDE_VIDEO_HOSTING.md`.

## 6. Landing site
Not in this phase (Phase 4 decision: landing site later). After Phase 6 is checked I will propose one follow-up: a
"Build any question" feature page with screenshots of the Wave 2 and Wave 3 parts.

## Steps (three batches; each ends with its tests and stops for your check)
1. **Batch 6a, diagrams:** `legend`, `venn`, `flow`, `timeline`, `mind_map`; samples TW01-TW06.
2. **Batch 6b, maths:** `number_bond`, `bar_model`, `graph` (bar, pictograph, dot plot, grid); makers `angle` and
   `coins_notes`; samples TW07-TW11.
3. **Batch 6c, puzzles and activities:** `word_search`, `crossword`, `cut_strip`; makers `maze` and `dot_to_dot`;
   samples TW12-TW16. Then the docs, guide steps, and a browser check of all TW questions on web, at 375 px and on
   phone web (scratch servers, never the real database).

Tests, new and touched files only: server `test_parts_wave3.py` (checks, HTML, Word, key and bank for each kind,
English and Urdu; puzzle placement is the same for the same seed), the fixture-drift tests and
`test_paper_pictures.py` for the makers; web and phone as above. Full suite at the end of the phase.

## Done when
All TW questions can be built on web and phone and print to HTML and Word with a correct answer key, in English and
Urdu, and you have checked each batch.

## Risks
- **Urdu word search and crossword:** Urdu letters change shape when joined; in a grid each cell shows the letter on
  its own (isolated form), and words run right to left. Teachers may find that odd; question 3 asks.
- **Crossword placement:** a few words with no shared letters cannot be joined. The editor says which ones and the
  teacher changes them; the app never prints a broken grid.
- **Graphs in Word:** the whole graph is a picture, so values cannot be retyped in Word; they are changed in the app.
- **Picker length:** 11 more kinds make the "Add part" list longer; the new "Puzzles" group and "More designs" keep it
  sorted.

## Questions for the user
1. Run Phase 6 in the **three batches** above, with your check after each? (Recommended.)
2. **Crossword and word search:** should the app place the words (with a Shuffle button), rather than the teacher
   placing each word by hand? (Recommended: works the same on web and phone.)
3. **Urdu puzzles:** allow Urdu word searches and crosswords with each letter shown on its own in its cell
   (recommended), or English only for puzzles?
4. **Coins and notes:** simple app-drawn Pakistani rupee coins and notes with the value written on them (recommended),
   or leave money out?
5. **Graph styles:** bar, pictograph, dot plot and an empty grid to plot on (recommended for Classes 1-8); add line
   graphs and pie charts now, or later?
6. **Dot-to-dot:** a fixed list of about 12 outlines drawn for the app (recommended), rather than making dots from any
   library picture (harder, and messy pictures give messy dots).

## Batch 6a: built (2026-12-02, uncommitted)
- **Server:** `parts.py` adds `legend`, `venn`, `flow`, `timeline` and `mind_map` (with a Venn check: 2 or 3 circles,
  no item in circle 3 of a 2-circle diagram). New `parts_diagrams.py` draws the four diagrams as scenes; the key is
  HTML on the page and an editable 2-column table in Word. `parts_key.py` gives each diagram's answer, and a diagram
  that asks nothing (all boxes filled in) counts as "Marked by the teacher". Labels "Key" / "علامات" and
  "Outside" / "دائروں سے باہر" in `urdu.py`. 4 designs under "More designs": Venn diagram, Flow or cycle, Timeline,
  Mind map. No migration.
- **Not as planned:** a timeline has no separate start and end (the first and last events are the ends), and the
  mind map's smaller words are printed, not left blank. Both keep the form simple; say if you want them.
- **Web and phone:** the plain form edits all five from the served field list, so no new editor was needed. New
  parts start with boxes to type into (`partsDocument.newPart`), the parts list names them ("Venn diagram: Can fly /
  Lays eggs"), and list rows are now called item / box / event / branch instead of "part" on both.
- **Samples:** TW01-TW06 in `parts-fixtures.json` (TW06 is an Urdu mind map).
- **Tests:** server `test_parts_wave3.py` 21, plus the Wave 3 parts in `test_parts_render.py`; all parts tests pass
  (287). Web blocks tests 120, phone `partsForm.test.ts` 12, `tsc` clean.
- **Checked:** the drawings in English and Urdu (fixes from the look: Venn words spaced out, outside items moved to the
  corner, Urdu mind-map words given room). On the scratch web app (8300 / 3300), "More designs" → "Venn diagram",
  typed two circles and an item with its place; it saved, left "still to fill", and the preview drew it.
- **Left for later batches:** phone web check and the guide steps come with batch 6c, as planned.

## Batch 6b: built (2026-12-02, uncommitted)
- **Server:** `parts.py` adds `number_bond`, `bar_model` and `graph` (checks: a bond needs 2 or 3 parts and its empty
  circle must exist; one "?" at most in a bar model; a pictograph with data needs its picture). New `parts_maths.py`
  draws them (left to right on Urdu papers) and works out the missing number of a bond or a bar for the key; a graph's
  key lists the rows left for the child. `makers.py` adds `angle` (with a protractor numbered from the right-hand
  arm) and `coins_notes` (plain app-drawn rupee coins and notes). 5 designs: Number bonds, Bar model, Read the graph,
  Draw the graph, Pictograph.
- **Field names:** the bond's and bar's numbers are `pieces`, not `parts`, so they never read like a question's list of
  parts (matters for the Phase 7 scan prompt). A graph row is drawn unless "Left for the child to draw" (`child`) is
  ticked, so a new "Read the graph" needs no ticking.
- **Web and phone:** the plain form again; new parts start ready to type into and the parts list names them
  ("Number bond: 10 = ? + 6"). The picture picker's "Create" tab lists Angle and Coins and notes by itself.
- **Samples:** TW07-TW11 (TW08 is an Urdu bar model).
- **Tests:** `test_parts_wave3.py` now 34 (bonds, bars, graph styles, keys, makers, nonsense values); render, designs
  and picture tests pass (200 in the touched files). Web blocks tests 121, phone 12, `tsc` clean.
- **Checked:** the drawings (fixes from the look: the side title moved above the scale, protractor numbers counted from
  the right). Scratch web app: "Pictograph" design opens with the right form; the catalog serves the 548 pictures
  (a "space" search finds the 8 planets) and the two new makers; Create → Coins and notes shows its fields.

## Batch 6c: built (2026-12-02, uncommitted)
- **Server:** `parts.py` adds `word_search` and `crossword` (new picker group "Puzzles") and `cut_strip`. New
  `parts_puzzles.py` places the words from the words and a `seed` (same input, same grid): a word search hides words
  across and down, slanting, or every way; a crossword starts from the word that shares letters with the most others
  and joins the rest where they cross, never side by side. A word that cannot be placed is "still to fill" (the draft
  saves, printing waits) and the editor's preview names it under the puzzle. Urdu puzzles fill with Urdu letters, one
  per cell, and are mirrored on Urdu papers. The clues and word list stay text in Word; the grids are pictures. The
  answer key lists the words and, on the page, shows the grid solved (words ringed, crossword filled in). Cut and paste
  prints numbered paste boxes, then a dashed strip of the pieces in a mixed (fixed) order; the key gives the order.
  `makers.py` adds `maze` (one way through, same maze for the same seed, `solution` draws the way) and `dot_to_dot`
  (12 outlines drawn for the app, counting in 1s, 2s, 5s or 10s). 3 designs: Word search, Crossword, Cut and paste.
- **Web and phone:** a Shuffle button for puzzles (the `seed` field is hidden), new parts start ready to type into,
  and the parts list names them. Helpers `PUZZLE_KINDS` / `shufflePuzzle` in the shared `partsDocument.js` (phone copy
  regenerated, types added to `partsDocument.d.ts`).
- **Samples:** TW12-TW16 (TW14 is an Urdu word search; TW16 uses full-width pictures, since a "Large" picture is only
  28 mm tall: too small for a maze).
- **Not as planned:** the answer key in Word lists the puzzle words as text; only the page version draws the solved
  grid.
- **Tests:** `test_parts_wave3.py` 50 (placement repeats for a seed and changes on Shuffle, letters really spell each
  word, Urdu fill, crossword numbering, words that do not fit, Word text, cut order, maze and dots). Web blocks tests
  122, phone 12, `tsc` clean.
- **Checked:** drawings and printed pages in English and Urdu (fixes from the look: crowded dot-to-dot outlines
  simplified, a margin inside the Urdu word-search frame, the crossword's first word chosen by shared letters). Scratch
  web app: added a Crossword from "More designs", typed CAT and XYZ; the preview said which word does not fit, Shuffle
  swapped which one, and the seed field stays hidden.

## Phase 6 status
Built: 17 part kinds' worth of Wave 3 (11 kinds, 4 makers + 2 more makers), 12 designs, 16 sample questions; guide
6.10 has three new steps (9-11); `MOBILE_QA.md` 6s lists the phone checks. Open: commit (you), the phone test, the
landing-site follow-up ("Build any question" page), guide video 6.10 still out of date (no recording unless asked).
