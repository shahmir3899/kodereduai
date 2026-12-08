# Word upload without AI: plan (built 2026-12-08, not committed)

**Goal.** A Word paper is read by our own code: free, no limit, no paper sent to another company. Gemini stays as a
"Read with AI" choice for papers the code cannot handle. PDF and photo reading are not changed.

No database migration. No new packages.

**Result on the 31 real files.** 309 questions, under half a second a file, nothing lost, and all 31 pass the print check.
44 questions carry a "check this" note (list in `PAPER_UPLOAD_NEXT_PLAN.md`, step 1 result, which also adds underlining,
answer lines and boxes, and standard writing space). A failed "Read with AI" goes back to the free reading. Tests: `test_paper_docx_rules.py`.

## What the real papers show

Branch 1, 2nd term, 31 Word files (our existing code, no AI):

- It finds 304 question lines, 290 of them with their marks. 16 of the 31 files already add up to 50.
- Most questions are few kinds: fill in the blanks, short answers with lines, choose the answer, tables to fill, match columns.
- Hard files: those with questions pasted as pictures (Class 4 Science Q1, Class 5 Maths Q1-4), and papers where most
  question lines are not found (Class 1, Junior 1 and Play Group Maths). Cause to be checked file by file.

## How it works

`read_docx` (exists) -> **new `paper_docx_rules.py`** -> the cleaning, marks check, pictures and review that Gemini's
replies already go through. The new code writes the same structure Gemini would, so saving and printing do not change.

1. **Split** the lines into heading, sections ("PART A", "حصہ اول") and questions.
2. **Recognise each question** from its instruction (English and Urdu), then its layout:

| On the paper | Becomes |
|---|---|
| "Fill in the blanks", gaps `____` or `-----` | Blanks, with a word bank when one is printed |
| "Choose / select / tick"; options in a table row, on one line, or in brackets | Multiple choice (Urdu option rows turned to reading order) |
| "True or false", `( )` at the line end | True / false |
| "Match", two-column table | Match columns |
| Numbered questions followed by lines or an empty table | Short or long answers with writing lines |
| Table with empty cells (meanings, opposites, plurals) | The same table |
| Only empty rows (essay, story, letter) | Writing lines |
| Sums in table cells | The same table, sums kept as text |
| Picture row with empty cells under it | Table with the pictures |
| "Attempt any five" | The choice is kept in the instruction |
| Oral / dictation | Oral question (exists) |
| **Anything else** | Its text, tables and pictures, in order, flagged "Check this question" |

3. **Nothing is lost.** A check compares every line, table cell and picture in the file with the result; anything missing
   is added to its question and flagged. AI reading cannot promise this.
4. A file with questions pasted as pictures says so and offers "Read with AI" or the photo scan.

What AI will still do better: finding blanks in unusual layouts, drawings inside one big picture, sums as real column sums.
Teachers will tidy up more on Play Group, Junior and Maths papers than on Class 3-5 language papers.

## Steps

| Step | Work | Done when |
|---|---|---|
| 1 | Splitter, the "anything else" rule, the nothing-lost check | All 31 files read; no text lost |
| 2 | Recognise the kinds in the table, English then Urdu | Targets below met |
| 3 | Upload uses it by default; "Read with AI" button in the review; many-files upload too | Web tests pass |
| 4 | Phone, docs, guide | Type checks and tests pass |

**Targets on the 31 files** (compared with the files and with the drafts Gemini already made; nothing saved to the live data):
every question that is typed in the file found with its printed number and marks; 8 of 10 recognised as the right kind;
no text lost; each read in a few seconds. Where a target is missed, the files are listed, not hidden.

Risk: the rules are tuned on one school's papers. Other schools' layouts fall to "anything else" until seen.

## The six surfaces

| Surface | Work |
|---|---|
| Web app | `WordPaperPage.jsx`, `BulkWordPapers.jsx`: Word files are read without AI (an `ai=1` option on `upload-docx`); "Read with AI" button, which replaces what is on the review screen after a warning. The wait text changes from a minute to a few seconds |
| Mobile view | The same pages; check the new button at 375 px |
| Mobile app | The same button in `WordPaperScreen.tsx`. The installed app gets the free reading without an update |
| Docs | This file, `API_ENDPOINTS.md`, `PAPER_IMPORT_IMPROVEMENTS.md` |
| User guide | Wording in `userGuide.json`. No videos |
| Landing site | Not needed: "Upload Word or PDF papers" is still true |

## Not in this plan

- Flash-Lite for PDFs and photos, and a monthly AI limit for each school: a separate plan, after a Gemini top-up.
- Reading English PDFs without AI: built later, see step 2 of `PAPER_UPLOAD_NEXT_PLAN.md`.
- Re-importing the 31 drafts: they are already saved and stay as they are.
