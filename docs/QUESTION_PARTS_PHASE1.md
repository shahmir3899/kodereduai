# Question Parts, Phase 1: the parts engine (server only)

Status (2026-11-28): approved (all three answers as recommended) and built, uncommitted. 193 new tests pass.
Main plan: `docs/QUESTION_PARTS_PLAN.md`.

## Built differently from the plan below (and why)
- `custom` is **not** an entry in `BLOCK_TYPES`: it is checked by `registry.is_parts()`. So the old type pickers and
  the scan prompt (both read `BLOCK_TYPES`) cannot offer it by accident before Phase 2.
- **Built-in activity designs still in their exact shape** (same part ids, nothing added) are drawn by today's
  `layouts.py` (`designs.to_old_block`), so they come out identical. A changed design is drawn by the general layout.
  Phase 4 therefore keeps the `layouts.py` drawing functions.
- **Word:** no "draw nested parts as one picture" fallback; nested layout parts become nested Word tables, which Word
  handles. Rows never split across pages; a numbered part starting with a row keeps its label on that line.
- The **matching** design is a 2-column `columns` part with `keys: number_letter` and `shuffle`, not a table.
- The answer key for parts lives in its own file, `paper_blocks/parts_key.py`.
- The tests are `test_parts_registry.py`, `test_parts_render.py`, `test_parts_answer_key.py`,
  `test_parts_designs.py` and `test_parts_document.py`.
Schema: `docs/paper-contract/parts.md`. Test set: `docs/paper-builder-v2-samples/parts-test-set/`.

## Goal
The server can save, check, preview, print (HTML/PDF), export to Word and make the answer key for `custom`
(parts) questions, with every Wave 1 part. Today's 20 types keep working unchanged beside them. No web or phone
editor changes yet (Phase 2 and 3), so teachers see nothing new.

## What does not change in Phase 1
- No database migration: questions live in the paper's existing `document` JSON field.
- The type picker on web and phone does not show `custom` (hidden from `GET paper-blocks/`).
- The scan keeps returning today's types.
- `document.version` stays 1. It becomes 2 in Phase 4, when the old types go. Neither editor reads it today, so
  nothing depends on the change.

## Files

### New
| File | What it holds |
|---|---|
| `backend/examinations/paper_blocks/parts.py` | `PART_KINDS` (every Wave 1 kind: fields, limits, defaults, picker group, which fields are content), validation with still-to-fill, the depth and size limits, `walk(parts)` (every part in print order, with list items expanded), `parts_for_api()` |
| `backend/examinations/paper_blocks/parts_scenes.py` | Scene builders for drawn parts: shape_label, outline, letter_rows, picture_repeat, compare, decoration, writing band and grid. Reuses `layouts.py` drawing code so these look exactly as today |
| `backend/examinations/paper_blocks/parts_html.py` | One HTML function per kind; layout parts with CSS flex / grid / table; right-to-left support |
| `backend/examinations/paper_blocks/parts_docx.py` | One Word function per kind (editable text and tables; drawn parts as pictures; fallback to one picture when Word cannot nest it) |
| `backend/examinations/paper_blocks/designs.py` | The 20 built-in designs (empty `custom` blocks) and `from_old_block(block)`, which builds the same question from an old-type block. The tests use it now; the scan uses it in Phase 4. It is not used to convert saved papers (decision 1: those are deleted) |
| `docs/paper-contract/parts-fixtures.json` | The photo's three questions (TS01-TS03) and 8 more test-set questions as JSON, shared by the server tests now and the web and phone tests later |

### Changed
| File | Change |
|---|---|
| `paper_blocks/registry.py` | `custom` block type (kind `parts`); `validate_block`, `block_to_fill`, `item_to_fill`, `per_item_marks` and `structure_row` hand `custom` to `parts.py`; `registry_for_api` hides `custom` until Phase 2 |
| `paper_blocks/html_renderer.py` | `render_html` sends `custom` blocks to `parts_html.py` (same question number, title, marks and preview tap-to-select as today) |
| `paper_blocks/docx_renderer.py` | `render_docx` sends `custom` blocks to `parts_docx.py` |
| `paper_blocks/answer_key.py` | `custom` blocks: answers from `walk`, numbered like the paper (Q1 (ii), Q2 row 3, matching pairs with the printed letter) |
| `paper_document.py` | `design` added to `BLOCK_KEYS`; question-bank copying for `custom` (rule below) |
| `views.py`, `urls.py` | `GET paper-parts/`: kinds, groups and built-in designs, the shape in `parts.md` section 10 |

## Question-bank rule for parts questions
- A `custom` block whose `design` is one of the text designs (`mcq`, `true_false`, `fill_blank`, `short_answer`,
  `long_answer`, `essay`) and whose first part is a list: **each list item becomes one bank question** of that type,
  with its text, options, answers and picture read from the item. This is exactly what happens today.
- Any other `custom` block (matching, activities, or a teacher's own design): **the whole question becomes one bank
  question** of type ACTIVITY (MATCHING for the matching designs), storing the block, as today's activity types do.
- Items or questions still to fill are not copied to the bank, as today.

## How drawn parts sit in a row
A row whose children are all drawn parts (for example 20 egg shapes) is drawn as **one scene**, laid out the way
`layouts.py` lays out today's missing numbers. So the built-in designs look the same as today, and Word gets one
picture instead of 20. A row mixing text and drawings is laid out by HTML, each drawing its own small picture.

## Steps (each ends with its tests)
1. **Parts registry and checks** (`parts.py`): kinds, fields, limits, still-to-fill, unknown kinds, depth over 3,
   more than 200 parts, `walk`.
2. **`custom` in the document**: registry hooks, `normalize_document` keeps `design`, structure rows count list
   items, total marks, print blocked while something is still to fill, bank copying by the rule above.
3. **HTML** for every Wave 1 part, English and Urdu (right-to-left), and the preview's tap-to-select.
4. **Word** for every Wave 1 part, including the nested-part fallback.
5. **Answer key** for every part that holds answers.
6. **Built-in designs** and `from_old_block` for all 20 types.
7. **`GET paper-parts/`.**
8. **Visual check**: a comparison page with each of the 20 sample types drawn the old way and from parts, side by
   side, plus TS01-TS03 and the 8 other fixture questions in English and Urdu. Screenshots go to the user.

## Tests
New files only, plus the existing files these changes touch:
- New: `test_parts_registry.py`, `test_parts_render.py` (HTML + Word), `test_parts_answer_key.py`,
  `test_parts_designs.py`, `test_parts_document.py` (save through the API, bank copying, total marks, print block,
  worksheets too, using the shared `seed_data` school).
- Touched, re-run: `test_paper_blocks.py`, `test_paper_document.py`, `test_paper_answer_key.py`,
  `test_worksheet_document.py`, `test_paper_structure.py`.
- The full suite is not run unless asked.

## Done when
- Each of the 20 types built from parts matches today's: same text, same options and answer spaces, same answer-key
  lines, and drawn types give the same drawing (same scene). Small spacing differences in text questions are allowed
  and shown in the side-by-side page.
- TS01-TS03 and the other fixture questions render correctly in HTML and Word, in English and Urdu.
- Old-type papers save, print and export exactly as before (existing tests pass).
- The user has seen the side-by-side screenshots.

## Questions for the user
1. **Bank storage:** the rule above (text designs give one bank question per item; everything else gives one
   ACTIVITY question per question, as today). Agree?
2. **"Same as today"** means same text, answers and drawings, with small spacing differences allowed in text
   questions, checked side by side. Agree?
3. **`document.version` → 2 in Phase 4**, not Phase 1 (no client reads it). Agree?
