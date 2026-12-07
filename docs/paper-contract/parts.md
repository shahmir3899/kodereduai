# Question parts: the saved shape (Phase 0 contract)

Status (2026-11-28): approved; Phase 1 built to it (`backend/examinations/paper_blocks/parts.py`). Covers every Wave 1 part. Wave 2 and 3 parts get their fields
here when their phase starts. Plan: `docs/QUESTION_PARTS_PLAN.md`. Test set:
`docs/paper-builder-v2-samples/parts-test-set/README.md` (TS01-TS35 below refer to it).

## 1. Where parts live
A paper or worksheet document keeps its current shape (`version`, `direction`, `header`, `blocks`). A parts
question is a block with `type: "custom"`:

```json
{
  "version": 2,
  "direction": "ltr",
  "header": {},
  "blocks": [
    {"type": "section_heading", "title": "Part - A"},
    {
      "id": "q1",
      "type": "custom",
      "title": "Choose the correct option.",
      "marks": 4,
      "design": "mcq",
      "data": {"parts": [ ...parts... ]}
    }
  ]
}
```

- `version` is 2 since Phase 4: every question block is `custom`; only `section_heading` stays as a separate block
  type. An old-type block that still arrives (an older phone app, the scan, an old bank question) is turned into parts
  on the server (`designs.to_parts_blocks`) and in the editors (`partsDocument.fromOldBlock`).
- `design` (optional): the built-in or saved design the question started from. The editor uses it only to show
  "Multiple choice" in the outline and to pick the question-bank type; the parts are what get drawn.
- `title`, `marks`, `bloom_level` stay on the block, as today.
- `beside` (optional, `true` only; 2026-12-01, `docs/PAPER_BUILDER_GAPS_PLAN.md` Gap 2): the question prints next to the
  question before it, each at half width with its own number and marks. Two to a row at most; a section heading ends a
  row. The rule is `registry.page_rows` on the server and `blockDocument.besideIds` in the editors; saving drops a
  `beside` that cannot print (first question, after a heading, a third in a row). A copied question starts on its
  own row; a copied structure keeps it.

## 2. Every part
```json
{"id": "p1", "kind": "text", "...": "the kind's own fields"}
```
- `id`: short text, unique inside the question. The editor makes it (`p1`, `p2`...). Answers, the Structure step and
  "still to fill" messages point at parts by `id`.
- `kind`: one of the kinds in section 4. Unknown kinds are an error.
- Common optional fields on any part:
  - `align`: `start` | `center` | `end` (start is right on Urdu papers).
  - `width`: whole number 10-100, percent of the space the part sits in (inside a row or a table cell).
  - `optional`: true when the part may be left empty (an MCQ's picture): nothing prints and nothing is "still to fill".

## 3. Rules for the whole tree
- **Depth:** at most 3 layout levels inside a question (for example list → row → frame). Content and answer parts
  sit at the bottom.
- **Size:** at most 200 parts in one question, counting every item of every list; at most 60 items in a list.
- **Direction:** the document's `direction` decides it. On `rtl` papers, rows, columns and tables run from the
  right; drawn parts are mirrored with the existing `Scene.mirrored()`. Text inside a part may mix English and Urdu.
- **Still to fill:** a content field marked *required* below that is empty is "still to fill" (saved and previewed,
  blocks printing), as today. A wrong kind of value or an out-of-range number is an error.
- **Answers:** a field named `answer` (or `answers`) holds the correct answer. It is never printed on the paper,
  only in the answer key.
- **Rich text:** every `text` field is the same HTML the editor already makes (`docs/paper-contract/rich-html.json`),
  including maths. Short labels (`label`, option text in Wave 1 parts) are rich text too, so maths works in them.
- **Pictures:** every `picture` field takes the existing picture forms: a library name, `{"upload": id}`,
  `{"make": ...}` or `{"url": "https://..."}`.

## 4. Wave 1 parts

### L1 `list`: numbered items sharing one design
| Field | Kind | Notes |
|---|---|---|
| `numbering` | `roman` \| `number` \| `letter` \| `none` | default `roman`; Urdu papers use Urdu letters for `letter` |
| `attempt` | int, optional | "attempt any N"; at most the number of items |
| `or_between` | bool, optional | prints "OR" (Urdu "یا") between the items; the child answers one (2026-12-01, Gap 3). Needs 2+ items; not with `attempt` |
| `template` | list of parts | the design of one item; layout fields only (style, size, how many per row) |
| `items` | list of objects, 1-60 | one per numbered item; each maps a template part `id` to that part's content fields |

- Content fields (text, picture, options, answers, labels) go in `items`; everything else stays in `template`.
  Each kind below marks which of its fields are **content**.
- An item may leave out a template part (that part is still to fill if it has a required content field).
- Besides template part ids, an item may hold `marks` (its own marks, used by oral questions), `bloom_level` and
  `question_id` (its question-bank link, set by the server).
- Each item is one question-bank question. The Structure step's "parts" is the number of items.
- Marks: the block's marks are shared over the items that count (`attempt`, 1 with `or_between`, or all), as today.
- With `or_between` there is no "Attempt any" note; the answer key labels later answers "OR b". Old-type text blocks
  (and the scan) carry `data.or_between` the same way; `from_old_block` moves it onto the list.

### L2 `row`: parts side by side
| Field | Kind | Notes |
|---|---|---|
| `children` | list of parts | |
| `per_row` | int 1-8, or `auto` | `auto` = as many as fit |
| `gap` | `s` \| `m` \| `l` | default `m` |
| `spread` | `start` \| `center` \| `spread` | where the items sit across the row; default `start` |
| `centre_last` | bool | a short last row sits in the middle (today's missing numbers) |

(Wave 2 adds `arrange: "path"` for TS07.)

### L3 `columns`: 2 or 3 aligned columns (matching)
| Field | Kind | Notes |
|---|---|---|
| `count` | 2 \| 3 | |
| `headings` | list of text, optional | one per column ("Column A", "Column B") |
| `columns` | list of `count` lists of parts | **content**; columns may have different lengths (TS10) |
| `box` | list of `none` \| `solid` \| `dashed`, one per column | box around each entry |
| `dots` | bool | a join dot (A6) beside each entry, facing the next column |
| `keys` | `none` \| `number_letter` | number the first column 1, 2 and the others a, b (Urdu الف، ب) |
| `shuffle` | bool | print the last column in a mixed order (today's Matching); the saved order is the true one |
| `answer` | list of links, optional | **content**; each link is `[[col, row], [col, row]]`, from one entry to the one it matches |

### L4 `table`
| Field | Kind | Notes |
|---|---|---|
| `rows`, `cols` | int 1-30, 1-12 | the editor's add / remove row and column buttons change these and `cells` together |
| `widths` | list of int, optional | percent per column; empty = equal |
| `border` | `all` \| `outer` \| `none` | default `all` |
| `heading_row` | bool | first row bold and shaded |
| `cells` | `rows` lists of `cols` cells | **content**; a cell is `{"parts": [...], "answer": "..."}`; an empty `parts` list is a space to write in |

### L5 `card`: framed box in sections
| Field | Kind | Notes |
|---|---|---|
| `sections` | list of 2-3 lists of parts | top to bottom, with a line between them |
| `border` | `solid` \| `dashed` | |

### L6 `frame`: a border around parts
| Field | Kind | Notes |
|---|---|---|
| `children` | list of parts | |
| `style` | `solid` \| `dashed` \| `rounded` \| `none` | Wave 2 adds `wavy` and `bubble` |
| `label` | text, optional | small label on the top edge |
| `height` | int, optional | in points, for drawing space; empty = fits its contents |

### C1 `text`
| Field | Kind | Notes |
|---|---|---|
| `text` | rich text, **content**, required | |
| `style` | `normal` \| `heading` \| `small` | |

### C2 `blanks`: text with gaps
| Field | Kind | Notes |
|---|---|---|
| `text` | rich text, **content**, required | `___` (three or more underscores) marks each gap; no `___` = one gap at the end |
| `blank_style` | `line` \| `dotted` \| `box` | default `line` (TS27 uses `dotted`) |
| `answers` | list of text, **content**, optional | one per gap, in order |

### C5 `shape_label`: a label inside a shape
| Field | Kind | Notes |
|---|---|---|
| `shape` | `cloud` \| `circle` \| `box` \| `egg` \| `star` \| `train_car` | `egg` from TS06 |
| `label` | short text, **content** | empty = a space for the child to write in |
| `size` | `s` \| `m` \| `l` | |
| `answer` | short text, **content**, optional | what goes in an empty shape |

A row of `train_car` shapes gets the engine automatically in front of it (today's train).

### C6 `outline`: big hollow letter or number
| Field | Kind | Notes |
|---|---|---|
| `text` | 1-2 characters, **content**, required | |
| `size` | `m` \| `l` \| `xl` | |

### C7 `letter_rows`
| Field | Kind | Notes |
|---|---|---|
| `rows` | list of lists of short text, **content**, required | at most 10 rows |

### C10 `picture`
| Field | Kind | Notes |
|---|---|---|
| `picture` | picture, **content**, required | |
| `size` | `s` \| `m` \| `l` \| `xl` \| `full` | heights 12 / 20 / 28 / 42 mm; `full` fills the width |
| `place` | `block` \| `beside` | `beside` floats it at the end of the text (today's MCQ picture) |

### C11 `picture_repeat`: the same picture N times, for counting
| Field | Kind | Notes |
|---|---|---|
| `picture` | picture, **content**, required | |
| `count` | int 1-12, **content** | today's limit of 7 is raised (TS04 has 8) |
| `size` | `s` \| `m` | |

### C12 `compare`
| Field | Kind | Notes |
|---|---|---|
| `mode` | `size` \| `length` | as today |
| `picture` | picture, **content** | required for `size` |
| `scales` | list of numbers 0-1, optional | default `[1, 0.5]` |

### C13 `decoration`
| Field | Kind | Notes |
|---|---|---|
| `name` | `train_engine` \| `stars` | more come with frame styles in Wave 2 |

### A1 `writing`: space to write
| Field | Kind | Notes |
|---|---|---|
| `style` | `lines` \| `dotted_lines` \| `band` \| `grid` | |
| `lines` | int 1-30 | for `lines` and `dotted_lines` |
| `rows`, `cols` | int 1-30 | for `band` (boxes per row) and `grid` |
| `band` | `four` \| `one` | for `band`: copybook ruling or one line |
| `colour` | `colour` \| `black` | for `band` |
| `filled` | object, **content**, optional | for `grid`: printed starts, keyed `"row,col"` from 1 (TS12: `{"1,1": "681", "2,10": "700"}`) |
| `answers` | object, **content**, optional | for `grid`: the expected cells, same keys |
| `answer` | rich text, **content**, optional | for `lines`: the model answer or points to look for |

### A2 `answer_box`
| Field | Kind | Notes |
|---|---|---|
| `size` | `s` \| `m` \| `l` | `s` fits a letter (T / F, C / U), `m` a number, `l` a word |
| `answer` | short text, **content**, optional | |

### A3 `answer_line`
| Field | Kind | Notes |
|---|---|---|
| `length` | `short` \| `medium` \| `full` | |
| `style` | `solid` \| `dotted` | |
| `answer` | text, **content**, optional | |

### A4 `options`
| Field | Kind | Notes |
|---|---|---|
| `options` | list of 2-6 `{"text": ..., "picture": ...}`, **content**, required | |
| `style` | `plain` \| `boxed` \| `tick` \| `bubble` \| `inline` | `boxed` = a row of boxes (TS01); `tick` = a box before each (TS18); `bubble` = (A)(B)(C) to fill; `inline` = after the sentence, separated by commas (TS22) |
| `keys` | `letter` \| `number` \| `none` | Urdu papers use Urdu letters for `letter` |
| `per_row` | `auto` \| 1 \| 2 \| 3 \| 4 | |
| `answer` | list of option numbers (from 0), **content**, optional | more than one = "circle two" (TS24) |

### A5 `true_false`
| Field | Kind | Notes |
|---|---|---|
| `answer` | `TRUE` \| `FALSE`, **content**, optional | prints "True / False" to circle |

### A6 join dot
Not a separate part: drawn by `columns` when `dots` is on.

### Wave 2, batch 5a (Phase 5, 2026-11-30)
An **entry** (in `mark_items`, `ordering`, `sort_groups`) is `{"text": ..., "picture": ...}`, either or both. An empty
list (no words, no entries yet) is "still to fill", never an error.

| Part | Fields | Answer |
|---|---|---|
| L7 `passage` | `title`*, `text`* (rich), `picture`*, `line_numbers` (each paragraph numbered), `style` solid / dashed / rounded / none | none |
| C3 `word_bank` | `title`* (empty = "Word bank" / "الفاظ"), `words`* (up to 20), `style`, `shuffle` (seeded, prints the same every time) | none |
| C9 `tiles` | `tiles`* (up to 20), `style` `plain` (boxes) / `join` (Urdu: letter + letter = ____), `shuffle` | `answer`* text |
| A8 `mark_items` | `entries`* (up to 12), `action` circle / tick (boxes printed) / colour / cross, `per_row` | `answer`*: the right entries' numbers from 0 |
| A9 `ordering` | `entries`* (as printed, mixed up), `layout` `beside` (a box before each; sentences go down the page) / `below` (a box under each), `per_row` | `answer`*: each entry's right place, from 1 |
| A10 `drawing` | `label`*, `picture`* (to add to), `height` s / m / l (40 / 70 / 110 mm), `style` solid / dashed / none | none (key: "Marked by the teacher") |
| D2 `sort_groups` | `groups`* (2-4 headings), `entries`*, `layout` `columns` (one table) / `boxes` (a box per group), `lines` per group | `answer`*: each entry's group number from 0 |

\* = content (filled per item in a list, dropped from saved designs).

### Wave 2, batch 5b (Phase 5, 2026-11-30)
| Part | Fields | Answer |
|---|---|---|
| C8 `trace` | `text`* (up to 40), `size` s / m / l, `repeats` 1-8, `guide` four / one / none, `model_first` (first copy solid) | none |
| D1 `label_picture` (group `diagrams`) | `picture`*, `pointers`* (up to 16: `{x, y}` in % of the picture's box, `side` left / right, `answer`), `size` s / m / l (box 300×200 / 330×280 / 360×380 units) | each pointer's `answer`; boxes are numbered left side top to bottom, then right |
| M1 `column_sum` | `numbers`* (2-4, digits only, up to 7), `operation` + / - / ×, `carry` (boxes above), `answer_boxes` | `answer`*, or worked out for the key when empty |
| M2 `long_division` | `dividend`* (digits, up to 7), `divisor`* (digits, up to 3, not 0), `lines` 0-10 | `answer`*, or worked out ("39 r 1") |

Changes to existing parts: `row` gets `arrange` (`flow` / `path`: a row of shapes along a winding line) with
`start_picture`* / `end_picture`*; `frame` `style` adds `wavy` and `bubble` (speech bubble) with `tail` start / center
/ end. Sums, divisions and labelled pictures are never mirrored on an Urdu paper (`Scene.keep_ltr`).

```json
{"id": "s", "kind": "sort_groups", "groups": ["Living", "Non-living"],
 "entries": [{"text": "cat"}, {"text": "stone"}, {"picture": "fish"}], "answer": [0, 1, 0]}
```

### Wave 3, batch 6a (Phase 6, 2026-12-02)
| Part | Fields | Answer |
|---|---|---|
| C4 `legend` (group `content`) | `title` (empty = "Key" / "علامات"), `rows`* (up to 6: `{picture*, text*}`), `style` frame | none |
| D4 `venn` | `circles`* (2 or 3 names), `entries`* (up to 15: `{text*, region, given}`); `region` is `1`, `2`, `3`, `12`, `13`, `23`, `123` or `out`; `given` prints the item in its place, otherwise it is listed above the circles to sort | each region with its items (entries not `given`) |
| D5 `flow` | `steps`* (up to 8: `{text, blank}`), `layout` line / down / cycle | the `blank` boxes' text, by the number printed on each |
| D6 `timeline` | `events`* (up to 10: `{date, text, blank}`; `blank` none / date / text) | the blank dates or events, numbered |
| D7 `mind_map` | `centre`*, `branches`* (up to 8: `{text, blank, more}`; `more` = up to 3 smaller words) | the `blank` branches, numbered |

The four diagrams are drawn (a picture in Word); the key's rows stay editable text in Word. A box left for the child
is empty with a small grey number, and the answer key uses that number. Samples: TW01-TW06 in `parts-fixtures.json`.

```json
{"id": "f", "kind": "flow", "layout": "cycle",
 "steps": [{"text": "Evaporation"}, {"text": "Condensation", "blank": true}, {"text": "Rain"}]}
```

### Wave 3, batch 6b (Phase 6, 2026-12-02)
| Part | Fields | Answer |
|---|---|---|
| M4 `number_bond` | `whole`, `pieces`* (2 or 3), `missing` whole / part1 / part2 / part3 (the empty circle), `layout` down / across | `answer`, or worked out from the others |
| M5 `bar_model` | `pieces`* (up to 6: `{value, label}`; one value may be `?`), `total` (or `?`) | `answer`, or the `?` worked out |
| M6 `graph` | `style` bar / pictograph / dot / grid, `title`, `rows`* (up to 10: `{label*, value 0-1000, child}`), `x_title`, `y_title`, `step`, `picture` (pictograph), `per_picture` | the values of rows with `child` (left for the child to draw) |

Makers: `angle` (`degrees` 0-360, `arc`, `show_degrees`, `protractor` numbered from the right) and `coins_notes`
(`values`: rupee coins 1 / 2 / 5 and notes 10-5000, drawn plainly with the value; `ten_as` note / coin). Number
bonds, bar models and graphs stay left to right on Urdu papers. Samples: TW07-TW11.

### Wave 3, batch 6c (Phase 6, 2026-12-02)
| Part | Fields | Answer |
|---|---|---|
| C7 `word_search` (group `puzzles`) | `words`* (up to 15), `size` 6-15, `level` easy (across, down) / medium (+ slanting) / hard (every way), `seed` | the words; the key page shows the grid with them ringed |
| Z1 `crossword` (group `puzzles`) | `entries`* (up to 15: `{word*, clue*}`), `seed` | the words by number, Across and Down; the key page shows the filled grid |
| A11 `cut_strip` | `pieces`* (up to 12, in the right order: `{text, picture}`), `labels` (under the paste boxes), `shuffle` (default on) | the pieces in order |

The app places puzzle words from the words and `seed` (`parts_puzzles.py`), so the same part always prints the same
grid; the editors' Shuffle button only adds 1 to `seed`. A word that cannot be placed makes the part still to fill (it
saves, but does not print) and the preview names it. Urdu puzzles show one letter per cell and are mirrored on an
Urdu paper. Makers: `maze` (`size` 5-15, `seed`, `start`, `end`, `solution`) and `dot_to_dot` (`shape` one of 12
outlines, `step` 1 / 2 / 5 / 10, `start`, `lines`). Samples: TW12-TW16.

### Scan reply (Phase 7)
The photo scan (`paper_scan_parts.py`) asks for `{"header": {...}, "questions": [{"title", "marks", "design"?, "parts"}]}`
with the parts above. A title with no parts is a section heading. A picture is one of: a box on the photo
(`{"crop": [ymin, xmin, ymax, xmax], "label"}`, 0-1000), a maker (`{"make": "clock", ...}`), or a library name. The
cleaner drops unknown kinds and bad settings with a note, and works out `design` when it is not given (the question bank
needs it to file numbered parts one by one).

## 5. How each part prints
| Part | HTML (preview and PDF) | Word |
|---|---|---|
| list, row, columns, table, card, frame | HTML layout (flex, grid, table) | Word table without borders (row, columns), Word table (table), bordered table cell (card, frame) |
| text, blanks, answer_line, options, true_false, answer_box | HTML text | editable Word text; boxes are bordered table cells |
| writing (lines) | HTML lines | Word paragraphs with a bottom border |
| writing (band, grid), shape_label, outline, letter_rows, compare, decoration, picture_repeat | Scene → SVG | Scene → picture |
| picture | `<img>` | picture |
| passage, word_bank, drawing | framed HTML block | bordered Word cell, editable text |
| tiles | boxes (join: boxes with + and =) | Word table of boxes (join: one line "[ ب ] + [ ا ] = ____") |
| trace, label_picture, column_sum, long_division, row with `arrange: path` | Scene → SVG (trace: dotted text) | picture (trace: dotted outline cut from the letters' outline, English and Urdu) |
| frame wavy / bubble | scalloped edge (CSS arcs) / rounded box with a tail | bordered Word cell (Word has no wavy or bubble border) |
| mark_items, ordering, sort_groups | HTML items (pictures as `<img>`), boxes, a headed table or boxes with lines | borderless Word table of items, "[      ]" boxes, a headed Word table with lines |

Layout parts become Word tables (nested where parts are nested); table rows never break across pages. A numbered
part that starts with a row gets its label in a narrow first column, so it stays on the line of its text.

## 6. The answer key
The key walks the parts in print order and lists every `answer` / `answers` it finds, numbered like the paper:
"Q1 (ii): bow down", "Q2: Muslims → in a masjid", "Q3 row 1: five hundred one". Matching links print as pairs, with
the letter Column B got after shuffling.

## 7. Built-in designs
Built-in activity designs still in their exact shape (same part ids, nothing added) are drawn by today's
`layouts.py` as one picture, so they look exactly as before; once a teacher changes the shape, the general part
layout draws them. Each of today's 20 types ships as a design: a `custom` block with its parts and empty content. They live in code
(`paper_blocks/designs.py`), not in the database. Saved school designs have the same shape, stored with a name.

| Design | Parts (template for lists) |
|---|---|
| `mcq` | list → [text, picture (optional), options] |
| `true_false` | list → [text, true_false] |
| `fill_blank` | list → [blanks] |
| `short_answer` / `long_answer` / `essay` | list → [text, writing lines 2 / 8 / 15] |
| `matching` | columns, 2, `keys: number_letter` (prints "Column A / Column B" in the paper's language when no
headings are given), `shuffle: true`, matches saved in `answer` |
| `match_columns` | columns, 2, dots on |
| `writing_grid` | writing grid |
| `handwriting_lines` | writing band |
| `missing_sequence` | row (centre_last) → shape_label × N |
| `count_write` | list (numbering none) → [row → picture_repeat, answer_box] |
| `compare_objects` | compare |
| `find_colour` | frame → outline + row of shape_label circles |
| `letter_grid` | columns → letter_rows, frame → picture |
| `picture_choice` | row → card [picture / options boxed] × N |
| `colour_picture` | frame → picture (full) |
| `picture_answer` | row → [picture, answer_line or answer_box] × N |
| `oral` | list → [text] |

**Designs made only of parts** (Phase 5, served with `"new": true`, a default `title` and a `hint`; the editors list
them under "More designs"): `word_bank_blanks` (word_bank + list → [blanks]), `passage_questions` (passage + list →
[text, writing 2]), `join_letters` (list → [tiles join]), `jumbled_words` (list → [tiles shuffled, writing 1]),
`mark_items`, `ordering`, `sort_groups`, `drawing`, `fact_sheet` (table 4 × 2, no lines, text + answer line),
`place_value` (table with Number / Th / H / T / O headings), `yes_no_table` (table: sentence, Yes box, No box);
batch 5b: `label_picture`, `trace` (list → [trace]), `column_sums` (row of 3 column sums), `long_division` (row of 2),
`number_path` (10 circles along a path), `name_pictures` (row of 3 speech bubbles → picture + dotted line). Their
questions go to the question bank as one ACTIVITY question.

## 8. Examples: the photo (page 01)

### TS01: Choose the correct option (boxed row)
```json
{
  "id": "q1", "type": "custom", "design": "mcq", "title": "Choose the correct option.", "marks": 4,
  "data": {"parts": [{
    "id": "p1", "kind": "list", "numbering": "number",
    "template": [
      {"id": "p2", "kind": "text"},
      {"id": "p3", "kind": "options", "style": "boxed", "keys": "none", "per_row": "auto"}
    ],
    "items": [
      {"p2": {"text": "<p>Masjid is a word from:</p>"},
       "p3": {"options": [{"text": "Urdu"}, {"text": "English"}, {"text": "Arabic"}], "answer": [2]}},
      {"p2": {"text": "<p>The meaning of masjid is a place to:</p>"},
       "p3": {"options": [{"text": "lay down"}, {"text": "bow down"}, {"text": "sit down"}], "answer": [1]}},
      {"p2": {"text": "<p>Muslims say prayers in a day:</p>"},
       "p3": {"options": [{"text": "3 times"}, {"text": "4 times"}, {"text": "5 times"}], "answer": [2]}},
      {"p2": {"text": "<p>We should respect:</p>"},
       "p3": {"options": [{"text": "only masjids"}, {"text": "all places of worship"}], "answer": [1]}}
    ]
  }]}
}
```

### TS02: Match the columns (headings, dots)
```json
{
  "id": "q2", "type": "custom", "design": "match_columns", "title": "Match the columns.", "marks": 4,
  "data": {"parts": [{
    "id": "p1", "kind": "columns", "count": 2,
    "headings": ["Column A", "Column B"], "box": ["solid", "solid"], "dots": true, "shuffle": false,
    "columns": [
      [{"id": "a1", "kind": "text", "text": "<p>Muslims worship</p>"},
       {"id": "a2", "kind": "text", "text": "<p>Christians worship</p>"},
       {"id": "a3", "kind": "text", "text": "<p>Hindus worship</p>"},
       {"id": "a4", "kind": "text", "text": "<p>Sikhs worship</p>"}],
      [{"id": "b1", "kind": "text", "text": "<p>in a mandir</p>"},
       {"id": "b2", "kind": "text", "text": "<p>in a gurdwara</p>"},
       {"id": "b3", "kind": "text", "text": "<p>in a masjid</p>"},
       {"id": "b4", "kind": "text", "text": "<p>in a church</p>"}]
    ],
    "answer": [[[0, 0], [1, 2]], [[0, 1], [1, 3]], [[0, 2], [1, 0]], [[0, 3], [1, 1]]]
  }]}
}
```
The printed order of Column B is kept as written (`shuffle: false`), because the teacher already mixed it.

### TS03: Write in words (table with an empty column)
```json
{
  "id": "q3", "type": "custom", "title": "Write in words.", "marks": 6,
  "data": {"parts": [{
    "id": "p1", "kind": "table", "rows": 6, "cols": 2, "widths": [20, 80], "border": "all", "heading_row": false,
    "cells": [
      [{"parts": [{"id": "c1", "kind": "text", "text": "<p>501</p>"}]}, {"parts": [], "answer": "five hundred one"}],
      [{"parts": [{"id": "c2", "kind": "text", "text": "<p>511</p>"}]}, {"parts": [], "answer": "five hundred eleven"}],
      [{"parts": [{"id": "c3", "kind": "text", "text": "<p>512</p>"}]}, {"parts": [], "answer": "five hundred twelve"}],
      [{"parts": [{"id": "c4", "kind": "text", "text": "<p>520</p>"}]}, {"parts": [], "answer": "five hundred twenty"}],
      [{"parts": [{"id": "c5", "kind": "text", "text": "<p>525</p>"}]}, {"parts": [], "answer": "five hundred twenty-five"}],
      [{"parts": [{"id": "c6", "kind": "text", "text": "<p>530</p>"}]}, {"parts": [], "answer": "five hundred thirty"}]
    ]
  }]}
}
```
The paper shows a "Test - Math" heading before this question: a `section_heading` block.

## 9. More examples from the test set (shape only)
- **TS04 Count and write:** list (numbering none) → template [row → [picture_repeat (count), answer_box m]].
- **TS06 Eggs:** row (per_row 5) → shape_label egg × 20 (some labelled), then picture (decoration, align end).
- **TS12 Write 681 to 700:** writing grid 2 × 10, `filled: {"1,1": "681", "2,10": "700"}`.
- **TS20 T or F in a box:** list (letter) → template [row → [text (width 80), answer_box s]].
- **TS22 Urdu, circle the correct answer:** document `direction: rtl`; list → template [text, options inline].
- **TS23 Write the time:** row (per_row 3) → [picture `{"make": "clock", ...}`, answer_box m] × 3.
- **TS28 Match places with minerals:** table 7 × 3, middle column empty, `widths: [35, 30, 35]`.
- **TS34 Picture | letter | picture:** columns count 3, pictures in columns 1 and 3 (cropped from the scan),
  letters in column 2.

## 10. Served to web and phone
`GET /api/examinations/paper-parts/` returns:
```json
{
  "version": 2,
  "kinds": [
    {"kind": "options", "label": "Options", "group": "answers", "hint": "Choices to circle, tick or fill.",
     "fields": [{"name": "options", "label": "Options", "kind": "list", "content": true, "min": 2, "max": 6, "fields": []}]}
  ],
  "groups": [{"id": "layout", "label": "Layout"}, {"id": "content", "label": "Text and pictures"},
             {"id": "answers", "label": "Answer spaces"}],
  "designs": [{"id": "mcq", "label": "Multiple choice", "parts": []}]
}
```
Field descriptions use the same shape as today's `paper-blocks/` (`name`, `label`, `kind`, `min`, `max`,
`choices`, `labels`, `optional`, `default`), plus `content: true` for fields that go in list items.
