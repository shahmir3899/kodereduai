# Word papers in, marks per question

Status (2026-12-07): **approved. All four batches built (Word upload; marks by question, web; phone app; docs, guide and landing line), uncommitted. Migration 0045 applied to Supabase 2026-12-07. Batch 3 checked in the browser build only, not on a real phone; setting up or fixing a marking scheme by hand stays on the website.**

## Goal
1. A teacher uploads a finished paper in Word (.docx). The app reads its questions and marks, the teacher checks them,
   and the paper is saved and linked to the exam.
2. In Marks Entry the teacher types marks for each question. The app adds them up, and that total goes to results and
   report cards as today.

## What I found
- **Reuse:** the photo scan already has the review screen, the question cleaning, picture storage and saving into the
  question bank. Only the first step (reading the file) is new.
- **Your 70 Word papers (2026-27):** nearly all print marks at the end of the question line, like `(5)`. All use
  tables, 39 have pictures, 4 have Word equations. Few print a total, so the exam's total is the check.
- **Question numbers repeat** in some papers (Class 4 Science has Q2 twice). The builder renumbers questions, so the
  marks columns must keep the number printed on the child's sheet.
- **One paper can serve two exams:** Class 2-A and 2-B have separate 2nd Term exams. `ExamPaper` can link to one only.
- **Totals can differ:** Class 3 Urdu papers print 30, but every 2nd Term subject is out of 50.
- **Live data:** 16 papers, none linked to an exam *subject*. 2nd Term total marks are already in for 5 exam subjects.
- **Student Responses** (the old per-question page) has 0 saved rows and does not feed report cards. It also depends on
  question-bank ids, which change when a paper is edited. Leave it alone; do not build on it.

## How it will work

### Part 1: Word to paper
1. Question Papers page: **Upload Word paper**. Choose class, subject, exam(s) and the file.
2. The server reads the .docx directly: text, automatic numbering, tables, equations and pictures in order. It goes to
   Gemini in one call per paper, using the existing question format. The wording is exact because nothing is OCR'd.
3. Our own code also finds the printed marks. Where it and the AI disagree, the question is flagged.
4. The review screen shows each question with its printed number and marks (both editable), flags, and a running
   total against the exam total, e.g. "45 of 50".
5. Save: the paper appears in Question Papers and its questions in the bank.

Limits: `.docx` only, 10 MB. An old `.doc` gets "Save it as .docx". Drawn shapes and picture-heavy Play Group / Junior
papers will need more fixing, because the server cannot see the page as printed. The photo scan remains for those.
The Word file is read and not kept: our storage gives public links, which is unsafe for an unsat exam paper.

### Part 2: link and marking scheme
- Saving creates a **marking scheme** on each chosen exam subject: question number, short title, maximum marks.
- It is a copy, so editing the paper later cannot disturb marks already entered.
- It must add up to the exam subject's total before per-question entry opens. To close a gap the teacher corrects a
  mark or adds a row (e.g. "Oral, 20"); an admin can change the exam total.
- Papers made in the Paper Builder get the same **Use for marks entry** button, so this is not only for Word papers.
- Once marks exist, a question cannot be removed, or its maximum set below a mark already given.

### Part 3: marks entry
- When a subject has a scheme, Marks Entry offers **By question** or **Total only** (as today).
- By question: one row per student, one column per question, total worked out. Enter / arrow keys move between boxes.
- A half-filled row is saved, but its total stays as it was until every question has a mark (0 must be typed). So a
  half-entered student cannot get a low result by mistake, and the existing publish check still reports them missing.
- Absent clears the row. Marks above a question's maximum are refused, on screen and on the server.
- Totals already entered stay. A later *Total only* change (also Excel, Aura or an old app) removes that student's
  question marks if the total differs; the web page warns first.
- The Excel template gets one column per question.

## Database (needs your sign-off): migration `examinations/0045`
All nullable, nothing dropped or changed:

| Table | New column | Holds |
|---|---|---|
| `ExamSubject` | `marking_paper` (link to `ExamPaper`) | the paper used; one paper can serve several exam subjects |
| `ExamSubject` | `marking_scheme` (JSON) | list of `{key, label, title, max}` |
| `StudentMark` | `question_marks` (JSON) | `{key: marks}` |

`StudentMark.marks_obtained` stays the one total everything reads, so results, report cards, ranks and the parent and
student pages need no change. Apply to Supabase by hand before the deploy.

## 1. Web app
- `ExamPapersPage`: Upload Word paper. `BlockScanReview`: printed number, marks and running total.
- Paper editor: Use for marks entry. `MarksEntryPage`: the By question grid, in its own component.
- Server: `paper_docx_reader.py` (new); `paper-uploads/upload-docx/`; `exam-subjects/{id}/marking-scheme/`; `bulk_entry`
  accepts `question_marks`; Excel template. File checks: real .docx, unzipped size limit, no outside links fetched.
- Who: the same rule as today (admin, principal, or the teacher of that class and subject).

## 2. Mobile view (website on a phone)
A 12-column grid does not fit, so on a phone By question shows **one student at a time**: question boxes, total, and
Previous / Next. Upload and review stack in one column.

## 3. Mobile app
- `MarksEntryScreen`: the same one-student view, saving as you move on.
- Upload Word paper from the phone's files (the file picker is already in the app), using the existing review screen.
- Needs a new APK; older APKs keep working with totals.

## 4. Docs
`BACKEND_APPS`, `API_ENDPOINTS`, `API_RESPONSES`, `FRONTEND_PAGES`, `MOBILE`, `MOBILE_QA` and the Paper Builder technical
reference.

## 5. User guide
6.4 Enter Marks (by question) and 6.10 Question Papers (upload Word). No video unless you ask.

## 6. Landing site
One line under Examination & report cards: upload Word papers, marks per question.

## Batches (each stops for your check)
1. **Word import:** server, web upload and review. Test on 10 Focus papers and report how many questions needed fixing.
2. **Link and marks entry:** migration, marking scheme, web grid, Excel. Check that a report card shows the total.
3. **Phone app:** marks by question, Word upload.
4. **Docs, guide, landing line.**

Not included: printing question marks on the report card, and weak-question / weak-topic reports. The saved data will
support both later.

## Questions (recommended answer first)
1. **Detail:** one mark per whole question (Q1, Q2...), or one for every sub-part (Q1 i, ii, iii)? *Whole question: your
   papers have about 4 to 17 questions; sub-parts could mean 50+ boxes per child.*
2. **Total mismatch:** must the paper add up to the exam total, or should the app scale it (27/30 becomes 45/50)?
   *Must add up, with extra rows such as Oral allowed. Scaling gives marks the teacher never wrote.*
3. **Migration:** OK to add the three columns above?
4. **Test:** may I send 10 Focus Word papers to Gemini (about 10 to 20 calls)? Nothing is saved to Supabase.
