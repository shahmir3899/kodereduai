# Question Parts, Phase 5: Wave 2 parts (from the Focus papers)

Status (2026-11-30): approved with the four recommended answers. **Batches 5a and 5b built, 5c makers built, uncommitted** (see the "built" sections at the end). The 5c library
pictures wait for the user's approval of the list before anything is downloaded. Main plan: `docs/QUESTION_PARTS_PLAN.md` (catalogue
IDs L/C/A/D/M used below). Earlier phases: `QUESTION_PARTS_PHASE1..4.md`. Phases 0-4 are built and uncommitted;
Phase 5 builds on them in the same working tree.

## Goal
Every test-set question tagged Wave 2 (TS07, TS09, TS11, TS14, TS15, TS17, TS27, TS32, TS35) can be built, printed
(HTML and Word) and given an answer key, on web and phone, in English and Urdu. Each new part arrives on server, web
and phone together, the same day.

## What Wave 2 adds

To keep the "Add part" picker short, some catalogue entries become **designs** (presets made of existing parts)
rather than new part kinds.

### New part kinds (11)
| ID | Kind | What a teacher sets | Prints as | Word | Answer key |
|---|---|---|---|---|---|
| L7 | `passage` | Title, rich text (poem, paragraph, case study), optional picture, line numbers on/off, frame | Framed text the questions after it refer to | Editable text | — |
| C3 | `word_bank` | Words (up to 20), frame style, "cross out as you use" note, shuffle on/off | Framed row of words | Editable text (bordered table) | — |
| C8 | `trace` | Text (letters, words, numbers; English or Urdu), size, repeats, guide lines on/off | Dotted outline text on handwriting lines | Picture | — |
| C9 | `tiles` | Tiles (words or letters), shuffle, style: plain / **Urdu join** (letters + "=" + answer line), answer | Boxed tiles; join style for Urdu | Editable text (table) | The answer |
| A8 | `mark_items` | Items (text or picture), what to do (circle / tick / colour / cross), which are right | A row of items to mark | Text items: editable; picture items: picture | The right items |
| A9 | `ordering` | Items (text or picture), slots shown as numbered boxes, the right order | Items with an empty box each, or a slot row | Editable text (table); pictures as pictures | The order |
| A10 | `drawing` | Height, border, optional printed picture to add to, label | Empty box (with the picture) | Editable (bordered cell); picture inside as picture | Note "teacher marks" |
| D1 | `label_picture` | Picture, pointers (each: point on the picture in %, side, answer), optional word bank, box size | Picture with lines to empty label boxes | Picture (boxes drawn in) | Each pointer's label |
| D2 | `sort_groups` | Group headings (2-4), items to sort (text or picture), which group each is in, layout (boxes / columns) | Items above headed empty boxes | Editable text (table) | Items per group |
| M1 | `column_sum` | Numbers (2-4 rows), operation (+ − ×), carry / borrow boxes on/off, answer (auto-worked, can be changed) | Digits lined up by place value, rule, answer boxes | Picture | The answer (and carries) |
| M2 | `long_division` | Dividend, divisor, working lines, answer (auto-worked) | Division bracket with working space | Picture | Quotient and remainder |

### Changes to existing parts
- **L2 Row:** a `path` arrangement: items along a winding line, with optional start and end pictures (TS07).
- **L6 Frame:** two more styles, `wavy` and `speech bubble` (tail side: left / right / bottom) (TS35).
- **C2 Text with blanks** is told about a word bank in the same question, so the editor offers the bank's words as
  answers (TS17, TS27). No schema change.

### New built-in designs (presets, no new kinds)
| ID | Design | Built from |
|---|---|---|
| D3 | Fact sheet ("Name: ______" rows) | Table, 2 columns, no borders, answer line in column 2 |
| M3 | Place value chart (Th H T O) | Table with a heading row, answer boxes |
| A7 | Tick list / Yes-No / rating rows | Table rows, each with Options in the tick style |
| — | Label the picture, Word bank + blanks, Join the letters, Sort into groups, Column sums, Put in order, Trace | One design per new kind, so they appear in "Add question" next to the 20 old types |

### New makers (pictures drawn by code, `makers.py`)
- **abacus**: columns (2-5), beads per column, labels Th H T O on/off ("what number does each abacus show").
- **ruler**: length in cm (1-15), with or without numbers, or a plain line of a given length ("draw lines of 7 cm").
- **thermometer**: scale range, step, mercury level, °C label.

### New library pictures (CC0, the existing Openclipart route in `pictures/SOURCES.md`)
Body outline (front), plant with root / stem / leaf / flower, seed parts, the planets (one each), plant cell,
animal cell, human intestine, microscope, Pakistan map outline (with provinces as a second picture), and computer
parts (monitor, CPU, keyboard, mouse, USB, CD). I list the chosen pictures (names, Openclipart ids, licence) for your
approval **before downloading anything**. Pictures I cannot find in clean CC0 line art are drawn for the app (like
the 15 drawn today) or left out; the list says which.

## How it works

### Server (`backend/examinations/paper_blocks/`)
- `parts.py`: the 11 kinds in `PART_KINDS` with fields, limits and defaults. Content fields are flagged so saved
  designs drop them. Answers live in `answer` fields, following the Phase 1 rule. Checks run with still-to-fill
  (lenient save, strict print). The `ANSWER_KINDS`, `DRAWN_KINDS` and `GROUPS` lists get a new picker group,
  **"Diagrams and maths"**.
- `parts_scenes.py`: scenes for `trace`, `label_picture`, `column_sum`, `long_division`, the row path and the
  new frame styles. They reuse `scene.py`, so one drawing serves both HTML (SVG) and Word (PNG). Urdu uses `mirrored()`.
- `parts_html.py` / `parts_docx.py`: renderers for each kind. Editable Word for text kinds, pictures for drawn kinds,
  as in the table above.
- `parts_key.py`: answer-key lines for each kind that has an answer.
- `designs.py`: the new built-in designs and presets, plus `designs_for_api` and `to_old_block` (not needed; new kinds
  have no old type).
- `makers.py`: abacus, ruler and thermometer, listed by `makers_for_api` so the picture picker shows them.
- `paper_document.py` bank sync: `mark_items`, `ordering`, `sort_groups`, `label_picture` and `tiles` count as one
  ACTIVITY question each, as Phase 4 does for activity designs. A `passage` is copied with the questions in the same
  block. No new bank question types.
- `GET paper-parts/` serves the new kinds, designs and makers. No new endpoints and **no migration**: everything
  lives in the saved document JSON.

### Shared helper (`partsDocument.js`, generated phone copy)
Defaults for new parts, items to fill, the column-sum and long-division working (so the editor can fill the answer
for the teacher), mark / order / sort answer helpers, and the pointer position maths for Label the picture. No
imports, as required for the phone copy.

## 1. Web app (`frontend/src/pages/examinations/blocks/`)
- Most new parts need no new editor code: their settings come from `PART_KINDS` through the existing
  `FieldInput` / `PartFields` path.
- New editors in `PartFields.jsx`, for the parts that need more than plain fields:
  - **Label the picture**: click on the picture to add a pointer, drag to move it, a list to type each label, a
    delete button.
  - **Column sum / long division**: number inputs with the worked answer shown, plus "use my own answer".
  - **Mark items / ordering / sort groups**: an item list, with a tick, an order number or a group to choose for
    each answer.
  - **Tiles**: a tile list, plus the Urdu join preview.
  - **Trace**: text with a live dotted preview.
- `PartPicker.jsx`: the new group; `TypePicker.jsx` shows the new built-in designs.
- Works in both the Paper Builder and the Worksheet Builder; the Structure step counts the new designs like the
  others.

## 2. Mobile view (the website on a phone browser)
- Checked at 375 px for each new editor. The Label-the-picture editor uses tap to place and drag to move, with
  pointer handles large enough for a finger (at least 32 px).
- Lists use the existing stacked layout. No new card-system pages (these are editor panels, not list pages).

## 3. Mobile app (`mobile/components/content/blocks/`)
- The same new editors in `PartFields.tsx` / `PartSettingsSheet.tsx`, from the shared helper:
  - Label the picture: tap the picture to place a pointer, drag to move it, labels in a sheet.
  - Column sum and long division, mark items, ordering, sort groups, tiles and trace, as on the web.
- The previews come from the server's HTML, as today, so the drawings are not rebuilt on the phone.
- One app build: Phase 5 ships with the same phone build as Phases 0-4 if that build has not gone out yet.
- Phone test list: `docs/MOBILE_QA.md`, new section 6q.

## 4. Docs
- `docs/paper-contract/parts.md`: schema and JSON examples for the 11 kinds and the changed parts.
- `parts-kinds.json`: rewritten from the server.
- `parts-fixtures.json`: the 9 Wave 2 test-set questions added (TS07, TS09, TS11, TS14, TS15, TS17, TS27, TS32,
  TS35).
- `parts-test-set/README.md`: coverage now says 35 of 35.
- `QUESTION_PARTS_PLAN.md` status, `API_ENDPOINTS.md` (the `paper-parts` description), `FRONTEND_COMPONENTS.md`
  (the new editors), and `pictures/SOURCES.md` (the new pictures).

## 5. User guide
- `frontend/src/data/userGuide.json`, section 6.10: add a few steps for the new parts (label a picture, word bank,
  column sum).
- Guide video 6.10 stays marked out of date in `GUIDE_VIDEO_HOSTING.md`. It is re-recorded only when you ask
  (Phase 4 decision 4).

## 6. Landing site
Not in this phase. A "build any question" feature page, with screenshots of the new parts, is worth making once Phase
5 is checked. I will propose it as a follow-up, not do it here (Phase 4 decision 4: landing site later).

## Steps (each ends with its tests; you check after each batch)
Three batches. Each batch adds its parts on server, web and phone, then stops for your check:
1. **Batch 5a, text and answer parts.**
   - Parts: `passage`, `word_bank`, `tiles` (with Urdu join), `mark_items`, `ordering`, `drawing`, `sort_groups`.
   - Designs: fact sheet, place value and tick list.
   - Test-set questions: TS15, TS17, TS27, TS32.
2. **Batch 5b, drawn parts.**
   - Parts: `label_picture` (with the click/tap pointer editor), `trace`, `column_sum`, `long_division`.
   - Changes to existing parts: the row path and the wavy and speech-bubble frames.
   - Test-set questions: TS07, TS09 and TS11 (first with an uploaded picture), TS14, TS35.
3. **Batch 5c, makers and pictures.**
   - Makers: abacus, ruler, thermometer.
   - Pictures: the library list for your approval, then the download and cleaning; TS09 and TS11 moved onto the
     library pictures.
   - Then the docs, guide steps, and a browser check of all 9 questions on web, at 375 px and on phone web.

Tests (new and touched files only):
- Server: `test_parts_wave2.py` (checks, HTML, Word, key and bank for each kind, English and Urdu), the
  fixture-drift tests, and `test_paper_pictures` for the new pictures.
- Web: `partsDocument.test.js` and `PartsEditor.test.jsx` (the pointer editor, column-sum working).
- Phone: `partsForm.test.ts`, plus `tsc`.

## Done when
All 9 Wave 2 test-set questions can be built on web and on phone, and each prints to HTML and Word with a correct
answer key, in English and Urdu. You have checked each batch.

## Risks
- **Urdu tracing:** a dotted outline of Nastaliq has to be drawn from the font's shapes in both SVG and PNG. If the
  PNG path cannot outline Urdu text cleanly, Urdu trace prints as light grey letters instead of dotted ones, and I
  tell you.
- **Label the picture in Word:** the whole part becomes one picture, so labels cannot be typed in Word. This follows
  decision 3 (drawn parts become pictures).
- **Picture finding:** clean CC0 line art for some science pictures (intestine, cells) may not exist. These get
  drawn for the app or dropped, and the list in batch 5c says which.

## Questions for the user
1. Should Phase 5 run in the **three batches** above, with your check after each? (Recommended; the alternative is
   one long build.)
2. Should **D3 fact sheet, M3 place value chart and A7 tick lists** be designs built from Table, as planned here,
   rather than parts of their own? (Recommended: the picker stays short and nothing new has to be printed.)
3. For library pictures, should I search Openclipart (CC0) and show you the list before downloading? (Recommended.)
   The alternative is drawing them all for the app, which looks plainer.
4. Should the answer for **column sums and long division** be worked out and filled in automatically, with a
   teacher able to change it? (Recommended.) The alternative is always typing it.

## Batch 5a: built (2026-11-30, uncommitted)
- **Server:** `parts.py` has 7 new kinds (`passage`, `word_bank`, `tiles`, `mark_items`, `ordering`, `drawing`,
  `sort_groups`). Answers are checked against their items and groups. An empty list (options, words, entries) is now
  "still to fill", not an error. Each kind has page, Word and key code (`parts_html.py`, `parts_docx.py`,
  `parts_key.py`), and the Urdu word "الفاظ" is added for the word bank.
- **Designs:** `designs.PARTS_DESIGNS` holds 11 designs served with `new: true`: the 7 parts' designs (word bank +
  blanks, read and answer, join the letters, jumbled words, mark, order, sort, draw) plus D3 fact sheet, M3 place value
  and A7 Yes / No table, all built from Table. They go to the bank as one ACTIVITY question; no migration.
- **Web:** `EntriesEditor` (items, with a tick, a place or a group each, wrapping on a phone), and "More designs" in
  the type picker. **Phone:** the same `EntriesEditor`, `PartSettingsSheet`, "More designs" in `TypePickerSheet`, and
  the default heading passed through.
- **Fixtures:** TS15, TS17, TS27 and TS32 added to `parts-fixtures.json`; `parts-kinds.json` rewritten.
- **Tests:** `test_parts_wave2.py` (18). 149 render / design tests and 108 document / bank / key tests pass. Web
  `partsDocument.test.js` 21 and `PartsEditor.test.jsx` 10 pass; phone `partsForm.test.ts` 10 pass; `tsc` 0 errors.
- **Browser check (scratch 8300 / 3300 / 8282):**
  - Web: added "Sort into groups", typed the groups and items and chose the groups; it saved with `answer [0, 1]`.
  - Web at 375 px: the item rows wrap, with no sideways scroll.
  - Phone (Expo web): the sheet shows each item's group; "More designs" → "Join the letters" made a question with its
    heading.
  - Printed: sample pages in English and Urdu (Urdu letters to join run right to left).
  - Two fixes came out of the check: the passage's picture now stays inside its frame, and the items to sort sit in a
    dashed box.
- **Not done in 5a:** the Structure step does not offer the new designs as row types (rows still use the old types;
  a parts question already in a paper keeps its row). Guide video 6.10 is still out of date.

## Batch 5b: built (2026-11-30, uncommitted)
- **Server:**
  - `parts.py` adds `trace`, `label_picture`, `column_sum` and `long_division`, and a new picker group "Diagrams and
    maths".
  - Changed parts: `row` can arrange shapes along a winding path, with start and end pictures (`registry.picture_refs`
    now also fetches `*_picture` keys); `frame` adds the wavy and speech-bubble styles, with a tail position.
  - Checks: sums take digits only, and a division can never be by 0.
  - `parts_scenes.py` draws the new parts.
  - Sums, divisions and labelled pictures stay left to right on Urdu papers (`Scene.keep_ltr`).
  - Trace letters are dotted on the page (SVG dashes) and in Word: the letters' outline is cut by a checker pattern,
    which also works for Urdu.
  - The answer key works out sums and divisions when no answer is typed, and lists the labels in box order.
- **Designs:** 6 more: label the picture, trace, column sums, long division, numbers along a path, name the pictures
  (17 made only of parts).
- **Web:** `PointerEditor` (click to add, drag to move) and `WorkedAnswer`. **Phone:** the same; there you tap a dot,
  then the picture. The web build of the phone app reads the click position (`offsetX`) when a tap gives none.
- **Fixtures:** TS07, TS09, TS11, TS14 and TS35 are added, so all 9 Wave 2 questions are now in the fixtures.
- **Tests:**
  - Server: `test_parts_wave2b.py` 17; 261 parts and render tests plus the document, bank and key tests pass.
  - Web: 35 pass. Phone: 11 pass, and `tsc` shows 0 errors.
- **Browser check:**
  - Web: added "Label the picture" with the library plant, clicked twice and dragged one dot; it saved as (30, 48)
    and (58, 31), and the printed boxes point to the same places.
  - Web at 375 px: no sideways scroll.
  - Phone (Expo web): the dots show in the same places; a tap added a pointer at (50, 88); "tap a dot, then the
    picture" moved it to (30, 70).
  - Printed samples in English and Urdu, plus Word's dotted trace.
- **Fixes found in the check:**
  - The new drawn parts were not wired into the page and Word renderers.
  - The wavy frame is now drawn with CSS arcs (the SVG edge looked broken).
  - Pictures in a speech bubble are now centred.
  - Carry and quotient boxes are now plain grey boxes.
  - Urdu trace has more room.
  - On the phone's web build, a tap gave no position.
- **Known limits:**
  - Word draws wavy and speech-bubble frames as plain boxes.
  - Moving a pointer does not change which side its box is on (set in the list).
  - The library has no body or plant-part line art yet (batch 5c).

## Batch 5c: makers built (2026-11-30, committed f684fbc2); pictures added 2026-12-02 (uncommitted)
- **Makers** (`makers.py`; web and phone build their "Create" forms from the served list, so nothing else changed):
  - **Abacus:** a number up to 99999, 2-5 rods, Th H T O labels; "empty" leaves the rods bare for the child to draw
    the beads.
  - **Ruler or line:** 1-15 cm. Printed at **true size** on the page and in Word (`parts_html.true_size`), so a child
    can measure it with a real ruler. A printer's "fit to page" setting can still shrink it.
  - **Thermometer:** °C scale (low, high, step), the reading in red; "blank" leaves the tube empty to colour in.
- **Tests:** `test_paper_pictures.py` `TestPhase5Makers` (4 tests, including the true-size ruler on the page and in
  Word); the existing "every maker draws with nonsense values" test covers all three.
- **Browser check:** printed sample (3 abaci, 3 thermometers, a 10 cm ruler, a 7 cm line: the line measures 70.0 mm);
  the web picker's Create tab lists Abacus, Ruler or line and Thermometer with their fields.
- **Fixes from the check:** larger labels on the abacus and thermometer; rulers no longer scaled to the picture size.
- **Library pictures** (list approved by the user 2026-12-02; details and ids in `pictures/SOURCES.md`):
  - From Openclipart (CC0): body outline, plant parts, Saturn (a copy of `planet`), Jupiter, digestive system,
    Pakistan map, and the computer parts mouse, system unit, USB stick, CDs, printer, speaker and a whole computer
    set.
  - Drawn for the app: Mercury, Venus, Mars, Uranus, Neptune, seed parts, plant cell, and, replacing their
    Openclipart picks after a look at the cleaned files, animal cell, monitor and keyboard.
  - Left out: Pakistan provinces map (no clean one; teachers upload their own).
  - Tagged `space`, `computer` and `science` (with an existing tag each), so they can be found by topic; Urdu names
    for all.
  - Tests: `test_paper_pictures.py` `TestPhase5LibraryPictures` (sources, page and Word loading, search in English
    and Urdu); the catalog tests keep checking files, safety and size.
  - Already in the library and reused: skeleton, plant, seed, earth, planet, microscope, computer, laptop,
    tooth, heart, lungs, brain, eye, ear, leaf, flower, globe.
  - Fixtures: TS11 now uses `plant_parts` (pointers moved to match). TS09 keeps `boy`: `body_outline` has no face
    for its eye, nose, mouth and ear pointers. The guide and landing site need no change (the picker lists the
    library itself).
