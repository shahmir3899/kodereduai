# Importing existing papers: improvements and plan

Found while importing 30 Branch 1 Word papers (2nd term 2026-27) on 2026-12-08. **Plan approved 2026-12-08. Parts A, B and C are built (uncommitted); D is not.**
Order asked for by the user: the fixes (Parts A-C) first, then PDF upload (Part D).
No database migration is needed.

## Part A: read Word papers correctly

| # | Problem | Cause | Change |
|---|---|---|---|
| A1 | Whole screenshots print instead of the drawing (Playgroup Urdu Q3, Q6) | `paper_docx_reader.py` ignores Word's crop (`a:srcRect`); 18 of this term's files have cropped pictures | Apply the crop when the picture is read; the same picture cropped two ways becomes two pictures |
| A2 | One picture holding several drawings is used whole, several times over (Junior 1 Urdu Q8) | `_WordPictures.resolve` accepts only `{"pic": N}` | Also accept `{"pic": N, "crop": [...]}`, reusing the photo scan's crop code; tell the model in the prompt |
| A3 | Numbered parts come back empty (Class 1 Maths Q1, Q14) | `_Cleaner.items` silently drops content whose key is not a template part's id (likely; confirm on the saved reply) | Accept content nested under a layout part; note anything dropped |
| A4 | Parts lost as "too deeply nested" (Class 1 Maths Q9) | `_Cleaner.part` drops them | Keep the inner parts in the parent instead |
| A5 | Printing refused over an empty part (Class 4 English Grammar Q1) | Correct refusal, but first seen at printing | Flag parts still to fill in the review |
| A6 | Repeated or skipped question numbers not noticed (7 papers) | No check | Flag in the review, with a "Renumber 1, 2, 3" button |
| A7 | Oral questions become headings and lose their marks (Class 3 Islamiat, Junior 1 English Q10), or get writing lines | `check_marks` needs a close title match | Oral, reading and dictation lines ("زبانی", "املاء") become questions without writing lines |

**Part A result.** Built as above, plus two causes found on the real files: lists whose parts have different layouts are
written out part by part, and the prompt asks for the picture number with every crop. Read again with the new code:
Class 1 Maths (nothing lost, 21 drawings), Playgroup Urdu (16 clean drawings), Class 3 Islamiat and Junior 1 English (oral
questions kept). Not tried again: the other papers, because the Gemini account ran out of prepaid credit (error 402).

| A8 | When Gemini has no credit the teacher is told to take "a clearer photo" | Show "the reading service is not available" (Word and photo). Built with Part B |
|---|---|---|

## Part B: print correctly

| # | Problem | Change |
|---|---|---|
| B1 | Empty writing grids block printing (Playgroup English, Junior 1 Urdu) | An empty table counts as a writing grid, not "still to fill" |
| B2 | "Time: 1 hour" printed when the file gives no time (the model's default of 60) | Imported papers leave the time out. Storing "no time" in `duration_minutes` would need a migration, so use a header option |
| B3 | "Attempt any two. Attempt any 2." | Skip the note when the title already says it (English and Urdu) |
| B4 | "Write in words" gets a short blank | Full-width line |
| B5 | Urdu heading prints "Term Exam 2026-27 - Playgroup nd2" | Keep English text in its own direction |

**Part B result.** Built as above, 2026-12-08 (tests in `test_paper_import_print.py`). Playgroup English and Junior 1 Urdu
now pass the print check. The time is left out of newly uploaded papers only (header option `hide_time`; "Print the time" switch in
the web and phone editors). B4 works while a file is read, so drafts already imported need a re-import to get it.

## Part C: faster uploading and linking

| # | Problem | Change |
|---|---|---|
| C1 | Saving took about 3 minutes locally (39 sub-questions): each is embedded inside the save | Embed after the save, outside the transaction. Not through Celery alone: production runs no worker |
| C2 | One file at a time | Choose many files; class and subject guessed from each heading; confirm in one table; read one after another, driven by the page with a progress bar |
| C3 | The exam's subject is not linked (`exam_subject`) | Send it when one exam is chosen |
| C4 | Cannot see which subjects have no paper | Paper status on the exam page: linked, empty draft or missing |
| C5 | A total that differs from the exam's is easy to miss | Warning on the paper list |

**Part C result.** Built 2026-12-08. C1: the embedding is worked out locally, so it was not the main cost: each new question
took 8 database trips, now 1 (links saved together, the vector saved with the question, no background task). C2:
`BulkWordPapers.jsx` (30 files at most); each paper is still checked before it is saved. C3: done on the server, so every
screen gets it; taking a subject off an exam no longer deletes its linked papers. C4: "Papers" button on the exam page and a
Paper column in an exam's View. C5: on the paper list and in C4. "B" papers (grammar) are often guessed as the main subject.

Since 2026-12-08 a Word file is read without AI by default: see `WORD_PAPER_WITHOUT_AI_PLAN.md`.

Not planned: keeping the original file. Storage links are public and the paper may not have been sat yet.

## Part D: PDF upload

1. The "Upload Word Paper" page becomes "Upload Paper" and takes `.docx` or `.pdf` (10 MB, 15 pages at most).
2. Each page is turned into an image with `pypdfium2` (new entry in `requirements.txt`; installed locally, must also build on Render).
3. Gemini reads the page images. For English, the PDF's own text goes along for exact wording. **For Urdu it does not**:
   text taken from these PDFs comes out broken, so Urdu is read from the image only.
4. Drawings are cut from the page image with the photo scan's crop code. Questions that run over a page end are read
   together, as all pages go in one call.
5. The same review, marks check, save and exam link as Word. Image-read wording can be wrong, so the review says to proofread it.
6. Like Word files, the PDF is not kept. Locked or broken PDFs are refused with a clear message.

**Part D result.** Built 2026-12-08 (`paper_pdf_reader.py`, `paper_scan_pdf.py`, tests in `test_paper_pdf.py`). The same
endpoints take both kinds of file, so several PDFs at once work too. The text decision is made page by page: a page with
Urdu on it is read from its picture only. Not tried yet: a real read by Gemini (still no credit, error 402, on 2026-12-08), so
the 6 PDF-only papers are not imported.

Since then, a PDF of English text is read without AI (step 2 of `PAPER_UPLOAD_NEXT_PLAN.md`); Gemini reads only the rest.

Test set: the 6 PDF-only papers, and the 5 that exist as both Word and PDF (the two results can be compared).

## The six surfaces

| Surface | Work |
|---|---|
| Web app | `WordPaperPage.jsx` (PDF, many files), `BlockScanReview.jsx` (new flags, renumber), exam page and paper list (C4, C5) |
| Mobile view | The many-files table uses the cards in `src/components/cards/`; check at 375 px |
| Mobile app | `WordPaperScreen.tsx`: accept PDF, show the new flags. One file at a time stays: bulk upload is web work. Needs a new APK |
| Docs | This file, `API_ENDPOINTS.md`, `WORD_PAPER_QUESTION_MARKS_PLAN.md` |
| User guide | Wording in `userGuide.json`. Videos only if asked |
| Landing site | One line in `landing.ts`: upload existing Word or PDF papers |

## Order and the drafts already imported

1. Part A, then B, with tests for each fix.
2. Re-import the drafts that A1-A4 improve. **This replaces their questions, so it needs approval, and skips any draft a teacher has edited since.**
3. Part C.
4. Part D, then import and link the 6 PDF-only papers.

Server and web changes can be deployed before the new APK; the old app keeps working with Word files.
