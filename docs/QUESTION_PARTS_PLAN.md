# Question Parts: build any question from parts (Paper Builder + worksheets)

Status (2026-11-28): plan approved. Phase 0 built: schema `docs/paper-contract/parts.md`, test set
`docs/paper-builder-v2-samples/parts-test-set/` (35 questions, 26 Wave 1 / 9 Wave 2). Waiting for the user's
approval of both before Phase 1. No code yet.

Update (2026-11-30): Phases 1-4 built, uncommitted (see `QUESTION_PARTS_PHASE1..4.md`). Decision 1 changed:
old papers are **converted** with `convert_old_type_papers`, after deploy. Next = Phase 5.

Update (2026-12-02): Phases 0-5 committed (f684fbc2; the 5c library pictures added 2026-12-02, uncommitted). Phase 6
(Wave 3: 11 kinds, 4 makers, 12 designs, samples TW01-TW16) built, uncommitted: `QUESTION_PARTS_PHASE6.md`. Old
papers are still to be converted after the deploy.

Update (2026-12-07): Phase 7 (photo to paper) built, uncommitted: `QUESTION_PARTS_PHASE7.md`. 86% of test-set questions
need no edit, about 7,800 tokens a page.
All phases are built. What is left is the release: `PAPER_BUILDER_RELEASE.md`.

## User decisions (2026-11-28)
1. **Old saved papers are deleted, not converted.** There are few. Papers and worksheets built on the old 20 types
   are removed once the parts builder can make them again (Phase 4). No converter is written. The delete still runs
   only after the user approves the exact list (counts per school) in chat, because it writes to Supabase.
2. **Flow layout, no free positioning.** Where a question needs a table, the teacher can add and remove rows and
   columns (and resize column widths) in the editor.
3. **Word export:** text, tables, lines and options stay editable Word text; drawn parts become pictures.
4. **Saved designs belong to the whole school**, not one teacher.
5. **Phone editor at full parity** with web, including Label the picture pointers and the crossword grid.
6. **Wave 2 (Focus-driven parts) before Wave 3** (broader K-12).
7. **Scan pictures: whatever is most accurate for the fewest tokens.** Settled as: one AI call per page, no extra
   calls for pictures (see Phase 7).

## Why
Papers and worksheets are built from about 20 fixed question types (`backend/examinations/paper_blocks/registry.py`).
Each type has its own form and its own drawing code in the HTML renderer, the Word export, the answer key and both
editors (web and phone). A new kind of question means changing all of them, and every new class and subject brings
new kinds. A real Focus paper (2026-11-28 photo: boxed options, matching with dots, "write in words" table) could
only be built with workarounds.

The aim: a question is put together from small **parts** (text, table, options, answer lines, pictures...) that can
be arranged in any order. Today's 20 types become ready-made starting points built from parts.

End goal: Aura reads a photo of a handwritten paper, picks the parts for each question, fills them, finds or crops
the pictures, and gives back a finished paper with no manual work. Before that, the manual builder must have every
part, on web and phone, for both papers and worksheets.

## Where the parts list comes from
1. **Today's 20 types.** Each one was taken apart into the parts it draws.
2. **Web research.** Printable worksheets and papers, Pre-K to Grade 12: maths, English, science, social studies,
   Urdu, Pakistani board papers (BISE, BSEK, AJK) and Cambridge IGCSE.
3. **Focus papers.** `D:\personal\Focus\Papers` (2018-2024, Play Group to Class 5): about 139 Word papers, Urdu
   PDFs and InPage files, and photo scans. Counts from the Word files: pictures about 1,200 times in 73 files,
   boxes about 1,400, text-box layouts in 118 files, tables in 108, maths equations in only 3.
4. **The user's photo** (G.K + Math test, 2026-11-28).

Source tags used below: **T** today's types, **W** web research, **F** Focus papers, **P** the photo.

## Design

### A question is a small tree of parts
- A question (block) keeps what it has today: number, heading, marks, Bloom level, "attempt any", numbering.
- A new block type, `custom`, holds `parts`: an ordered list. Each part has `{id, kind, ...its fields}`. Layout
  parts hold child parts.
- At most 3 levels deep, and a limit on parts per question, so papers stay printable and editable on a phone.
- **Flow layout, not free positioning.** Parts stack down the page or sit side by side in rows, columns and tables.
  Nothing has x/y positions, so the paper prints the same on any page size, in Word and on a phone. The one
  exception is "Label the picture": its pointers sit at positions on the picture (percent of its width and height).
- **Tables grow in place.** Table (L4), Columns (L3) and Sorting groups (D2) have add / remove row and column
  buttons, and optional column widths (percent). Each new cell starts empty (a writing space).

### One parts registry (same idea as today's block registry)
- `PART_KINDS` in a new `paper_blocks/parts.py`: every part with its fields, limits and defaults. Web and phone read
  it from the server (`GET paper-parts/`), the server validates saved papers against it, and the scan prompt is built
  from it, so nothing is hand-copied.
- Each part kind has one HTML renderer, one Word renderer and, if it holds answers, one answer-key reader.
- Drawn parts (shapes, clouds, number bonds, makers) reuse today's Scene code (SVG for HTML, PNG for Word).

### Repeating parts
"Parts list" (L1) holds one **template** (which parts each item has) and a list of **items** (the content). This is
how MCQ, short answers and fill in the blanks work today. It keeps:
- the Structure step's "number of parts",
- copying each item into the question bank as its own question,
- marks shared across items, and "attempt any N".

### Answers
Any part that can hold an answer (options, blanks, answer box, matching, true/false, ordering, labels...) stores it
in an `answer` field. The answer key walks the tree and lists the answers in print order. Matching keeps its
shuffled Column B.

### Word export rule
Per part, not per question: text, tables, lines and options stay **editable Word text**. Drawn parts (shapes,
makers, diagrams) become **pictures**. A mixed question is a mix of both.

### Urdu and bilingual text
Every part works right-to-left from day one: HTML uses `dir="rtl"` and drawn scenes use the existing `mirrored()`.
Headings may mix English and Urdu (seen in Focus papers).

### Saved designs (whole school)
Any teacher can save a question's design (its parts without the content) for the whole school, e.g. "Urdu letter
joining, 5 rows". Everyone in the school sees it in the picker; the person who saved it, and school admins, can
rename or delete it. The 20 built-in types are designs that ship with the app (in code, not in the database) and
cannot be deleted.

## The parts catalogue (47 parts)
Similar parts are merged, so the editor picker shows about 25 entries, grouped. **Wave** says when each part is
built (see Phases).

### L. Layout parts (hold other parts)
| ID | Part | What it does | Source | Wave |
|---|---|---|---|---|
| L1 | Parts list | Numbered items (i / 1 / a) sharing one template; attempt any N; marks per item | T | 1 |
| L2 | Row (flow) | N per row, wraps, centres a short last row, gap; also "text with a picture beside it". Wave 2 adds a winding **path** arrangement with start / end pictures (TS07) | T, F | 1 (path: 2) |
| L3 | Columns | 2 or 3 aligned columns, optional headings (Column A / B, Words / Opposites); columns may differ in length (extra distractors) | T, F, P | 1 |
| L4 | Table | Rows × columns, borders on/off, heading row; any cell holds parts or is empty for writing | T, P, F | 1 |
| L5 | Card | Framed box split into sections (picture on top, options below) | T | 1 |
| L6 | Frame | Border around anything: solid, dashed, rounded, wavy, speech bubble; optional label | T, F | 1 |
| L7 | Passage / source | A paragraph, poem, case study or diagram that several questions refer to | W, F | 2 |

### C. Content parts (what is shown)
| ID | Part | What it does | Source | Wave |
|---|---|---|---|---|
| C1 | Rich text | Bold, underline, maths, Urdu, mixed direction, heading style | T, F | 1 |
| C2 | Text with blanks | `___` becomes a writing gap; answers stored per blank | T | 1 |
| C3 | Word bank | Framed list of words to choose from | W, F | 2 |
| C4 | Key / legend | "🍎 = 2 apples" for pictographs and maps | W | 3 |
| C5 | Label in a shape | Cloud, circle, box, egg, train car, star; text or empty for writing | T, F | 1 |
| C6 | Big outline letter / number | Hollow, for colouring | T | 1 |
| C7 | Letter rows / word search | Letters spread across rows; word-search grid with hidden words | T, W | 1 (rows), 3 (search) |
| C8 | Trace text | Dotted letters, words, numbers or shapes to trace (English and Urdu) | W, F | 2 |
| C9 | Tiles | Jumbled words or letters in boxes; Urdu joining: letters + "=" + answer line | W, F | 2 |
| C10 | Picture | Library, upload, made or cropped from a scan; size | T | 1 |
| C11 | Picture repeated N times | For counting, up to 12 (today 7) | T, F | 1 |
| C12 | Compare | Same picture big and small; long and short object | T | 1 |
| C13 | Decoration | Train engine, stars, simple borders | T, F | 1 |

### A. Answer spaces (where the child writes or marks)
| ID | Part | What it does | Source | Wave |
|---|---|---|---|---|
| A1 | Writing space | One part, three styles: plain or dotted lines (N); handwriting band (four-line or one line, colour or black, split into boxes); writing grid (rows × columns, cells may hold printed starts like "681") | T, F | 1 |
| A2 | Answer box | Small box for a number, word or letter (C/U, T/F) | T, F | 1 |
| A3 | Answer line | One line, after the text or under a picture; dotted with [marks] for board style | T, F, W | 1 |
| A4 | Options | A/B/C keys; plain, boxed (photo Q.A), tick boxes, inline after the sentence, or bubbles (board answer sheet); 1/2/3/4 per row; one or more correct | T, P, W, F | 1 |
| A5 | True / False tag | Printed "True / False" to circle | T | 1 |
| A6 | Join dot | A dot to draw a line from (matching) | T | 1 |
| A7 | Tick boxes | Checklist, Yes / No, rating rows | W, F | 2 |
| A8 | Mark items | A row of items to circle, tick or colour (even / odd, odd one out, find and colour) | F, W, T | 2 |
| A9 | Ordering slots | Numbered boxes to put items in order (ascending, quietest to loudest, story pictures) | F, W | 2 |
| A10 | Drawing area | Empty box to draw in, optionally with a printed picture to add to ("draw the shadow of the tree") | F | 2 |
| A11 | Cut-out strip | Dashed scissors line with pieces to cut, plus a "paste here" area | W | 3 |

### D. Diagrams and organisers
| ID | Part | What it does | Source | Wave |
|---|---|---|---|---|
| D1 | Label the picture | Picture with pointer lines to empty label boxes; optional word bank (planets, seed, body parts, maps) | W, F | 2 |
| D2 | Sorting groups | Headed boxes or columns to sort into (T-chart, living / non-living, chemical / physical) | W, F | 2 |
| D3 | Fact sheet | "Label: ______" rows (a preset of Table, listed for the picker) | F | 2 |
| D4 | Venn diagram | 2 or 3 circles with labels | W | 3 |
| D5 | Flow / cycle | Boxes joined by arrows, in a line or a circle (water cycle, food chain) | W, F | 3 |
| D6 | Timeline | A line with dates and gaps | W | 3 |
| D7 | Mind map | A centre with branches | W | 3 |

### M. Maths layouts
| ID | Part | What it does | Source | Wave |
|---|---|---|---|---|
| M1 | Column sum | +, −, × lined up by place value; carry / borrow boxes; answer line | W, F | 2 |
| M2 | Long division | Division bracket with working space | W, F | 2 |
| M3 | Place value chart | Th H T O headings (a preset of Table) | W | 2 |
| M4 | Number bond | Joined circles (whole and parts) | W | 3 |
| M5 | Bar model | Rectangle split into labelled parts | W | 3 |
| M6 | Graph area | Axes with labels: empty, part-drawn bars, pictograph, or a grid to plot on | W | 3 |

### Z. Puzzles
| ID | Part | What it does | Source | Wave |
|---|---|---|---|---|
| Z1 | Crossword | Grid with numbered cells, Across / Down clues | W | 3 |
| Z2 | Word search | Covered by C7's search style | W | 3 |

### Makers (pictures drawn by code, used inside any Picture part)
- Existing: shape, repeat, clock, fraction, number line, ten frame, dice, tally, squared paper.
- New: **abacus** (F, "what number does each abacus show"), **ruler / line of a given length** (F, "draw lines of
  the lengths given"), **thermometer** (F, temperature scales), **maze**, **dot-to-dot**, **angle / protractor**,
  **coins and notes** (candidate, common in Class 1-3 maths).

### Picture library additions (for the parts above)
Body parts, planets, seed and plant parts, plant / animal cell, human intestine, microscope, Pakistan map and
provinces, flags, computer parts and storage devices. Pictures cropped from a scan stay as school uploads.

### Text styles (not parts; options inside Rich text)
Underline, circle a word, highlight, dotted answer line, marks in brackets on the right, bilingual heading.

### Paper-level needs found in Focus papers
- Several subjects on one sheet ("Test - G.K", then "Test - Math"): section headings with their own marks.
- A separate answer sheet (2 Focus files).
- These stay paper-level features, not parts.

## Today's 20 types as parts
| Type | Parts |
|---|---|
| MCQ | L1 → C1 + C10 + A4 |
| True / False | L1 → C1 + A5 |
| Fill blanks | L1 → C2 |
| Short / Long / Essay | L1 → C1 + A1 lines (2 / 8 / 15) |
| Matching | L4 with headings → C1, C1 (Column B shuffled) |
| Match the columns | L3 → (L6 + C1 or C10 + A6) on each side |
| Writing grid | A1 grid |
| Handwriting lines | A1 band |
| Missing numbers | L2 → C5 (cloud / box / train car), optional C13 engine |
| Count and write | L3 → C11, A2 |
| Compare objects | C12 |
| Find and colour | L6 → C6 + A8 circles |
| Letter grid | L3 → C7, L6 + C10 |
| Picture with choices | L2 → L5 (C10 / A4) |
| Colour the picture | L6 → C10 |
| Picture with answer space | L2 → C10 + A3 or A2 |
| Oral | L1 → C1, marks per item |
| Section heading | C1, heading style |

The user's photo: Q.A = L1 → C1 + A4 boxed. Q.B = L3 with headings → C1 + A6. Math Q1 = L4 (number column, empty
column).

## Behaviour that must survive the change
- Answer key (and Matching's shuffled Column B).
- Each item copied into the question bank; questions shared between papers are copied, never edited in place.
- Structure step: question rows, parts count, templates and "copy from a paper".
- Lenient save, strict print: empty required values are "still to fill", not errors.
- Counting helper ("1 to N, leave every k-th empty"), auto-shrinking text in small boxes.
- Bloom chart, total marks, "attempt any".
- Urdu right-to-left, Word export, picture uploads fetched once before rendering.
- Worksheets use the same document code as papers (`paper_document.py`), so they get parts at the same time.

## Phases
Rules for every phase:
- Plan the phase's details with the user before code; end with tests of the new and touched files only, then the
  user's check. Full test suite only at the end of a phase if asked.
- Nothing is committed or pushed without approval. Migrations are applied to Supabase only after checking the
  database engine and getting approval.
- Old types keep working until Phase 4, so the live app is never without a builder.

### Phase 0: contract and test set
- Write the part schema and JSON examples in `docs/paper-contract/parts.md` (every Wave 1 part, plus the photo's
  three questions as full JSON).
- Pick about 30 real questions from `D:\personal\Focus\Papers` plus the 2026-11-28 photo as the **test set**: copy
  the images to `docs/paper-builder-v2-samples/parts-test-set/` (no student names), with a table saying which parts
  each question needs and which wave covers it.
- **Done when:** the user approves the schema and the test-set table.

### Phase 1: parts engine (server)
- New `backend/examinations/paper_blocks/parts.py`: `PART_KINDS` (fields, limits, defaults, picker group), validation
  with still-to-fill, `GET paper-parts/`.
- New `parts_html.py` and `parts_docx.py` renderers; drawn parts reuse `scene.py`; RTL through `mirrored()` and
  `dir="rtl"`.
- `custom` block type in `registry.py`; `paper_document.py`, `answer_key.py`, question-bank copying and Structure
  rows (`structure_row`) understand parts.
- All Wave 1 parts (L1-L6, C1, C2, C5, C6, C7 rows, C10-C13, A1-A6).
- **Done when:** each of the 20 built-in types, rebuilt from parts, renders to HTML, Word and answer key matching
  today's output (`test_parts.py`), and the photo's three questions render correctly in English and Urdu.

### Phase 2: web editor
- In `frontend/src/pages/examinations/blocks/`: a parts editor (tree outline, grouped part picker, move up / down
  and drag, delete, duplicate), a settings panel per part built from `PART_KINDS`, table row / column buttons, live
  preview, and "Save design for the school".
- Saved designs: new model (school, name, parts without content, created by), with endpoints and a migration.
- Works in both `QuestionPaperBuilderPage` and `WorksheetBuilderPage`.
- **Done when:** a teacher can build every test-set question that Wave 1 covers, on a paper and on a worksheet, and
  print it.

### Phase 3: phone editor (full parity)
- In `mobile/components/content/blocks/`: the same tree as a list with sheets; add, move, delete, duplicate, table
  rows and columns, saved designs. The rules are shared through `mobile/services/shared/blockDocument.js`.
- Label the picture: tap on the picture to place a pointer, drag to move it. Crossword: tap cells to set black and
  number squares (when Wave 3 adds it).
- **Done when:** the same test-set questions are built on the phone, checked in the browser test setup, with the
  phone test listed for the user.

### Phase 4: switch over and delete old papers
- "Add question → MCQ" (and every other type) now creates a parts question from its built-in design. The Structure
  step and its templates make parts questions.
- **Delete old papers:** a management command lists every paper and worksheet still holding old-type blocks
  (counts per school, titles). The user approves the list in chat; only then does it delete them (dry run first).
- Remove the old type forms and renderers (`text_blocks.py`, per-type editor code, `BLOCK_TYPES` entries). Keep the
  `layouts.py` drawing functions: built-in activity designs are drawn by them (Phase 1); the scan returns parts only (until Phase 7, it keeps its current prompt mapped to parts).
- **Done when:** no code path draws an old type, all tests pass, and the user has checked one paper of each built-in
  design on web and phone.

### Phase 5: Wave 2 parts (driven by Focus papers)
L7, C3, C8, C9, A7-A10, D1-D3, M1-M3; abacus, ruler and thermometer makers; frame styles (wavy, speech bubble); new
library pictures. Each part arrives on server, web and phone together.
**Done when:** every test-set question tagged Wave 2 can be built on web and phone.

### Phase 6: Wave 3 parts (broader K-12)
C4, word search, A11, D4-D7, M4-M6, Z1; maze, dot-to-dot, angle and coins makers.
**Done when:** each part has a sample question rendering in English and Urdu, on web and phone.

### Phase 7: Aura, photo to paper
- Extend `paper_scan_blocks.py` to return parts; its prompt is built from `PART_KINDS` and the library names, so it
  can never drift from the editor.
- **Pictures (decision 7: most accurate for the fewest tokens):** the same single AI call per page returns, for
  each picture, either a library name, a maker (clock 3:00, abacus 245...) or a box around it on the photo. No extra
  AI calls for pictures. Then, with no AI: a library name or maker is used as given, and a box is cropped from the
  photo locally and saved as a school upload. Hand drawings the model is not sure about stay as crops, so the paper
  looks like the original. Measure both paths on the test set; if library matches are often wrong, switch to
  "crop unless it is a maker".
- The existing scan review screen shows what was guessed; Aura gets a tool to run the scan from chat.
- **Done when:** on the test set, the share of questions needing no edit is reported to the user, along with tokens
  per page.

## Risks to watch
- **Word export of nested parts:** tables inside rows inside frames are hard in Word. Fall back to a picture for
  a part Word cannot lay out, and list it in the export.
- **Phone screen size:** a 3-level tree is tight on a phone; the list view must show the depth clearly.
- **Scan output size:** a parts tree is longer JSON than today's blocks, so the scan may need a bigger output
  limit; check the tokens per page in Phase 7.
