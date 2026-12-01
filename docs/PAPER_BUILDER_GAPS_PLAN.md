# Paper Builder: three gaps found in the Focus papers

Status: **built 2026-12-01, uncommitted.** Approved the same day with the defaults below (latex2mathml, 2 per row,
"OR" / "یا"). Gap 3, Gap 1 and Gap 2 built on server, web and phone; tests listed under each gap. Phone build needed
for the side-by-side switch only. Still open: a look at a real printed page and the Word file in Word.

## Why

We checked the 70 real Focus papers (`D:/personal/Focus/Papers/Paper 2026-27`, 2nd term and 2026-27, Play Group to
Class 5) against the Paper Builder. About 90–95% of their questions can be typed as they are. Three things cannot:

1. **Maths in the Word download.** Class 3–5 Maths papers carry fractions (13 in Class 3 2nd term, 19 in Class 4,
   8 in Class 5). Print and PDF draw them with KaTeX, but the Word file prints the equation's code
   (`\frac{3}{4}`), because `html_sanitize.sanitize_for_docx` keeps only the LaTeX `<annotation>`.
2. **Two questions side by side.** Junior 2 Maths puts "Q11 Add" and "Q12 Subtract" next to each other; Junior 1
   English does the same for short questions. The builder only stacks questions, so these papers run longer.
3. **"OR" choices.** Class 5 Maths: "a. 18, 20 **OR** b. 22, 33". Today this can only be "Attempt any 1", which is
   not what the school prints.

No database change: everything lives in the paper's document JSON. No migration.

Order of work: **Gap 3 → Gap 1 → Gap 2** (smallest first; Gap 2 touches the most files).

---

## Gap 3: "OR" between parts

**Idea.** A new field on the `list` part (the numbered parts that every text question is made of):
`or_between` (bool, label "Print OR between the parts (answer one)").

**Backend** (`backend/examinations/paper_blocks/`)
- `parts.py`: add the field to `PART_KINDS['list']`. When true, the list counts as "attempt 1"
  (`attempt_count`, line ~435), and the check needs at least 2 items. If `attempt` is also set, `or_between` wins
  and the check reports it, so the editor clears one.
- `text_blocks.attempt_note`: no "Attempt any 1." note when `or_between` is on.
- `urdu.py` labels: `'or': 'OR'` and `'or': 'یا'`.
- `parts_html._list` and `parts_docx._list`: print a centred bold "OR" / "یا" line between items.
- `parts_key.py`: the answer key lists both answers with "OR" between them.
- Scan prompt (built from the part list): picks up the new field automatically; add one hint line so a scanned
  "a ... OR b ..." becomes this list.

**Tests:** extend `test_parts_render.py` (HTML + Word print the OR line, English and Urdu, no attempt note),
`test_parts_registry.py` (check rules), `test_parts_answer_key.py`.

---

## Gap 1: real equations in the Word download

**Idea.** Turn each equation into Word's own maths (OMML), so a fraction is a real stacked fraction that the
teacher can still edit in Word. Anything we cannot turn falls back to readable text (`3/4`, `x²`), never to code.

**Backend**
- New `paper_blocks/docx_math.py`:
  - `latex_to_omml(latex)`: LaTeX → MathML with the small pure-Python library **`latex2mathml`** (new line in
    `backend/requirements.txt`, no system packages), then our own walk from MathML to OMML for what school papers
    use: numbers, letters, signs (`mn`, `mi`, `mo`, `mtext`, `mrow`), fractions (`mfrac` → `m:f`), powers and
    subscripts (`msup`/`msub`/`msubsup`), square and nth roots (`msqrt`/`mroot` → `m:rad`). Mixed numbers like
    `2\frac{1}{3}`, `\times`, `\div`, `\le` come out right because they are just these pieces.
  - `latex_to_text(latex)`: the fallback (`\frac{a}{b}` → `a/b`, `^2` → `²`).
- `html_sanitize.py`: a `docx_pieces(html)` that returns text and equations separately (the existing stripper
  with a private marker around each equation, then split), instead of one flat string.
- `text_blocks._add_lines` → also places equations as OMML runs. Callers that today use
  `sanitize_for_docx` for question text switch to it: `parts_docx._rich`, `_blanked`, option text (line ~330),
  entries (line ~198), and the answer key's Word lines (`answer_key._rich`).
- `docx_urdu.py`: leave `m:oMath` alone when it sets right-to-left on runs, so maths inside an Urdu line stays
  left-to-right.

**Tests:** new `test_docx_math.py` (fraction, mixed number, power, root, × ÷, an unknown command falling back to
text, an equation inside an Urdu paragraph), plus one test that builds a Class 5-style paper and finds `m:f` in
the Word file.

**Ask:** OK to add `latex2mathml`? The no-library choice is our own small LaTeX reader for the same pieces; more
code to keep, and it breaks more easily on odd input.

---

## Gap 2: two questions side by side

**Idea.** A question can be marked "Put next to the question before". Two such questions share one row, each half
the page wide, each with its own number, title and marks. At most 2 per row. A section heading ends a row.

**Backend**
- `paper_document.py`: `beside` (bool) added to `BLOCK_KEYS`, checked as a bool, kept only when the question
  before it is a question that is not already paired.
- `registry.structure_row`: keeps `beside`, so a copied structure keeps the layout.
- `html_renderer.render_html`: pairs go in `<div class="q-pair">` (CSS grid, 2 columns, `break-inside: avoid`).
  Right-to-left papers put the first question on the right, as Urdu papers do.
- `docx_renderer.render_docx`: a pair is a 2-column borderless table; each cell gets the title and the parts.
  `_title` and `render_block_docx` take a container (cell or document) and a width, so drawn parts
  (column sums, pictures) are drawn half width.
- The editors' preview needs nothing extra: each question still carries its `data-block` mark.

**Tests:** new `test_paper_beside.py` (pair in HTML and Word, numbering and marks table unchanged, third
`beside` in a row is dropped, section heading ends a pair, Urdu order).

---

## The six surfaces

### 1. Web app
- Gap 2: `frontend/src/pages/examinations/blocks/BlockForm.jsx` gets a "Put next to the question before"
  checkbox under Title / Marks, hidden on the first question. A short note shows when the question is wide
  (a table with many columns, a passage): "Wide questions may look squeezed."
  `blockDocument.js` keeps `beside` when it copies or reorders blocks. Test in `__tests__/BlockForm.test.jsx`.
- Gap 3: nothing to build. The list part's form is made from the server's part list (`PartFields.jsx`), so the new
  checkbox shows by itself. Check it once.
- Gap 1: nothing; the Word download button stays the same.

### 2. Mobile view (phone browser)
Not needed beyond a check. The A4 preview and print page are made by the server, so pairs and "OR" show there the
same on a phone. The new checkbox sits in the existing form, which is already responsive. One look at 375 px wide.

### 3. Mobile app (`mobile/`)
- Gap 2: same checkbox in `mobile/components/content/blocks/BlockForm.tsx`; keep `beside` in `useBlockPaper.ts`
  when blocks are moved or copied. This needs a new app build (or OTA update) to reach phones.
- Gap 3: shows by itself (`PartFields.tsx` builds from the server list); no new build needed.
- Gap 1: the phone's "Download Word" gets the fix from the server.

### 4. Docs
- `docs/paper-contract/parts.md` and the `parts-kinds.json` fixture: the `or_between` field.
- `docs/paper-contract/` block notes: the `beside` key.
- `docs/CURRICULUM_LESSONPLAN_QBANK_PAPERBUILDER_TECHNICAL_REFERENCE.md`: one paragraph each on Word maths, pairs
  and OR.
- This file: mark each gap done as it ships.

### 5. User guide
- `frontend/src/data/userGuide.json`, Paper Builder chapter (guide 6.10): three short steps: "Put two short
  questions side by side", "Give a choice with OR", "Fractions in the Word download stay as real fractions".
- Guide videos: no new recording (no video unless asked). None of the existing videos goes wrong; the new options
  just are not shown in them.

### 6. Landing site
Not needed. The landing page sells the Paper Builder in broad terms; these are details. Optional: one line in
`frontend/apps/educationai-landing-astro/src/content/landing.ts` ("Word download keeps maths as real equations").

---

## Deploy
Backend (with the new `latex2mathml` package) + web together. Phone: Gap 3 and Gap 1 work with the current app;
Gap 2's checkbox needs the next app build, but pairs made on the web already print right from the phone.

## Questions for the user
1. OK to add the `latex2mathml` package for Word maths?
2. Side by side: only 2 questions per row, OK? (The papers never put 3.)
3. OR printed as a centred bold "OR" (Urdu "یا") between the parts, OK?
