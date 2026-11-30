# Question Parts, Phase 2: the web editor

Status (2026-11-29): approved (all four answers as recommended) and built, uncommitted. Main plan:
`docs/QUESTION_PARTS_PLAN.md`.

## Built (2026-11-29)
- Server: `QuestionDesign` + migration `0044_question_design` (applied to the scratch SQLite and test databases, and
  to Supabase on 2026-11-29 with the user's approval; it was the only pending migration), `examinations/question_designs.py`
  (`question-designs/`), `parts.strip_content`, `key` allowed on list items. Tests: `test_question_designs.py` (6).
- Web: `partsDocument.js`, `PartsEditor.jsx`, `PartsOutline.jsx`, `PartPicker.jsx`, `PartFields.jsx`,
  `SaveDesignDialog.jsx`; `BlockPaperEditor`, `TypePicker` ("Build your own", "School designs" with rename / delete),
  `StructureEditor` and `blockDocument.js` (Structure rows keep parts questions; bank picker keeps the design).
  Tests: `partsDocument.test.js` (12), `PartsEditor.test.jsx` (8); all 96 Paper Builder web tests pass.
- `docs/paper-contract/parts-kinds.json`: the served part list for web and phone tests, kept current by
  `test_parts_designs.py`.
- Browser check on scratch servers (web 3300 → backend 8300, SQLite): built TS01 (boxed options) and TS03
  (20/80 table with answers) on a paper, saved a school design, printed page and answer key checked.

## Found and fixed while building
- `applyStructure` dropped any question type it did not know: applying the Structure step would have deleted parts
  questions. It now keeps them (marks, numbered parts grown or shrunk, empty ones only).
- Changing an option inside a numbered part made two updates from the same old copy, so the second undid the first.
- "Cancel" in the save-design dialog was a submit button (the shared `Button` has no default type), so Enter closed
  the dialog without saving.

## Not done yet
- Only 2 of the 26 Wave 1 test-set questions were built by hand in the browser; the others are covered by the
  server fixtures and the editor tests, not built by clicking.
- Worksheets use the same editor (and their saving is tested on the server) but were not opened in the browser.
- `partsDocument.js` is not yet in the phone's generated shared files (`scripts/build-rich-editor.mjs`): Phase 3.
Server side (Phase 1): `docs/QUESTION_PARTS_PHASE1.md`. Schema: `docs/paper-contract/parts.md`.

## Goal
On the web, a teacher can build any question from parts, on a paper and on a worksheet, see it on the live A4
preview, print it, and save its design for the whole school. Done when every test-set question that Wave 1 covers
(26 of 35, `docs/paper-builder-v2-samples/parts-test-set/README.md`) can be built on the web and printed.

## What stays the same in Phase 2
- "Add question → Multiple choice" (and the other 19 types) still adds today's question types. They become parts
  questions in Phase 4, when the old types are removed.
- The preview, autosave, printing, Word export and answer key already handle parts questions (Phase 1); they are
  not changed.
- The phone app is not changed (Phase 3).

## How a teacher meets it
1. **Add question** opens the type picker as today, with two new groups at the top:
   - **Build your own**: "Blank question" (empty parts), and "Start from a built-in design" (any of the 20 types as
     parts, ready to change: add a column, box the options, put a picture beside).
   - **School designs**: designs saved by teachers of this school (decision 4: shared with the whole school).
2. The right-hand panel for a parts question shows:
   - **Heading and marks** (as today).
   - **Parts outline**: the question's parts as an indented list ("Numbered parts → Text, Options"). Each row has
     move up / move down, duplicate and delete; rows can also be dragged within the same layout part.
     Clicking a row selects that part.
   - **Add part**: a picker grouped Layout / Text and pictures / Answer spaces, with each part's one-line hint.
     A new part goes inside the selected layout part, or after the selected part.
   - **Settings of the selected part**: built from the server's part list (`GET paper-parts/`), like today's question
     forms are built from `GET paper-blocks/`.
3. **Save design for the school**: saves the question's parts without its content (and keeps the number of numbered
   parts, rows and columns), under a name the teacher types.

## Editors for the special part fields
Plain fields (text, rich text, numbers, choices, pictures, lists of words) reuse today's `FieldInput`. New editors:

| Part | Editor |
|---|---|
| Numbered parts (list) | Two tabs: **Design** (the parts of one numbered part, edited like any other parts) and **Parts** (one card per numbered part with only its content fields: text, options, answers, pictures). Add, remove and reorder parts; "Attempt any"; numbering style. |
| Columns | One list per column (2 or 3) with add / remove / reorder entries (text or picture); headings; boxes and dots; "Correct matches": for each entry of the first column, choose its match from a drop-down. |
| Table | A small grid of the cells. Buttons: add / remove row, add / remove column (decision 2), column widths in %. Clicking a cell edits its parts (empty = a space to write in) and its answer. |
| Card | One parts list per section (2 or 3 sections). |
| Options | One row per option (text and picture) with a "correct" tick; style, letters, per line. |
| Writing grid | Rows and columns, plus a small grid of boxes to type printed starts ("681") and answers. |

## Files

### New (web)
| File | What it holds |
|---|---|
| `frontend/src/pages/examinations/blocks/partsDocument.js` | Pure helpers, no React, so the phone can share them in Phase 3 (generated by `scripts/build-rich-editor.mjs` like `blockDocument.js`): find a part by path, add / move / duplicate / delete parts, a new part from its field defaults (with a fresh id), resolve list items, table rows and columns, strip content for a saved design, a one-line summary of a part, "still to fill" for parts questions. |
| `frontend/src/pages/examinations/blocks/PartsEditor.jsx` | The right-hand panel for a parts question: heading, marks, outline, add part, settings. |
| `frontend/src/pages/examinations/blocks/PartsOutline.jsx` | The indented part list with move, duplicate, delete and drag. |
| `frontend/src/pages/examinations/blocks/PartPicker.jsx` | The grouped "Add part" picker. |
| `frontend/src/pages/examinations/blocks/PartFields.jsx` | The special editors in the table above (list, columns, table, card, options, writing grid). |
| `frontend/src/pages/examinations/blocks/SaveDesignDialog.jsx` | Name a design and save it for the school. |

### Changed (web)
| File | Change |
|---|---|
| `blocks/BlockPaperEditor.jsx` | Loads `GET paper-parts/` once; shows `PartsEditor` for a `custom` question and `BlockForm` for the rest. |
| `blocks/TypePicker.jsx` | The two new groups (Build your own, School designs). |
| `blocks/blockDocument.js` | `isQuestionBlock`, `blockSummary`, `stillToFill`, `blockHasContent`, `duplicateBlock`, `structureFromBlocks` and `applyStructure` understand `custom` (through `partsDocument.js`). |
| `blocks/StructureEditor.jsx` | A parts question shows as a row named after its design; marks editable; its parts count changes only when its first part is a numbered list (adds empty parts or removes empty ones, as today). |
| `services/api.js` | `getPartKinds`, and `listDesigns` / `saveDesign` / `renameDesign` / `deleteDesign`. |

### New / changed (server)
| File | Change |
|---|---|
| `examinations/models.py` + migration | `QuestionDesign`: school, name, parts (JSON, content stripped), based_on (built-in design id, optional), created_by, created_at, updated_at. Unique name per school. **The migration is applied to Supabase only after checking the database and getting the user's approval.** |
| `examinations/paper_blocks/parts.py` | `strip_content(parts)`: keeps the design, empties content fields, keeps the number of list items as empty items. |
| `examinations/views.py` (or `paper_pictures.py`), `urls.py`, `serializers.py` | `question-designs/`: list (everyone in the school), create (any teacher; parts checked with `validate_parts_block` and stripped server-side), rename and delete (the teacher who saved it, or a school admin / principal). Tenant-scoped like every other view. |

## Steps (each ends with its tests)
1. **Server: saved designs** (model, migration file, endpoints, permissions, content stripping).
2. **`partsDocument.js`** and its tests (vitest).
3. **Parts editor shell**: `PartsEditor`, `PartsOutline`, `PartPicker`; plain fields through `FieldInput`; wired into
   `BlockPaperEditor` and the type picker (Blank question, built-in designs).
4. **Special editors** (`PartFields.jsx`): list, options, columns, table, card, writing grid.
5. **Saved designs on the web**: save dialog, School designs group, rename / delete.
6. **Structure step, duplicate, question-bank picker** for parts questions.
7. **Browser check**: build the photo's three questions and the other Wave 1 test-set questions on a paper and on a
   worksheet in the browser (local servers, the dev test school, never the Supabase school data unless the user
   says so), print them, and send screenshots.

## Tests
- Server: `test_question_designs.py` (save, strip, list per school, another school cannot see, rename / delete
  permissions, bad parts refused).
- Web: `partsDocument.test.js`, `PartsEditor.test.jsx` (add, move, delete, nest, list items, table rows and
  columns, options correct tick, columns matches), plus the existing `BlockPaperEditor` and `StructureEditor` test
  files re-run.
- Only new and touched test files are run while building.

## Done when
- The 26 Wave 1 test-set questions are built on the web (paper and worksheet), look right on the preview and in
  print, and their answer keys are right.
- A design saved by one teacher appears for another teacher of the same school and not for another school.
- Existing question types, the Structure step and the bank picker work as before.
- The user has seen the screenshots.

## Questions for the user
1. **Built-in types stay as they are until Phase 4**; Phase 2 adds "Build your own" and "School designs" beside them.
   Agree? (The other way, switching every type to parts now, would put the change in teachers' hands before the
   phone editor exists.)
2. **Outline + settings panel** to edit parts (the question still shows live on the A4 preview), rather than editing
   directly on the preview. Agree?
3. **Saved designs:** any teacher can save one; only the teacher who saved it, or a school admin / principal, can
   rename or delete it. Agree?
4. **A saved design keeps its size** (for example "5 rows", "3 columns"), with the content removed. Agree?
