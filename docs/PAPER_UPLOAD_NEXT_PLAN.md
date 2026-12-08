# Paper upload, next three steps: plan (2026-12-08; all three steps built, not committed)

**Aim.** Any paper a teacher uploads is broken into questions and rebuilt in the Paper Builder's one format. The teacher's
layout is thrown away on purpose; the teacher's *questions* must all survive.

No database migration. One new package (`pdfplumber`, free, step 2). Deploy server and web together, then one new APK.
The 31 papers already imported are not touched.

## The rule this plan follows

| Thrown away: the builder decides | Kept: it is part of the question |
|---|---|
| Fonts, colours, text size | Wording, order, marks |
| Margins, spacing, page breaks | Underlining that a question refers to |
| Heading, name and marks box | How many lines a child gets to write on |
| Table borders and column widths | Boxes to answer in |
| Where a picture sits | The picture, big enough to use |
| Numbering style and repeated or skipped numbers | Space for working (from the standard table below) |

## Step 1: one uniform format, nothing needed is lost

Checked on 2026-12-08 against six originals. Each of these is lost today without a warning:

| Problem (example) | Cause | Fix |
|---|---|---|
| Underlined word (Class 1 English Q6) | `paper_docx_reader` ignores underlining | Keep it as `<u>`, only on words (not on blanks, or a whole line). Check it prints in both PDF and Word |
| 4 to 9 answer lines became 1 (Class 5 Science Q3, Q4) | One long run of `_` wraps over several lines in Word; we shorten it to one blank | Count lines from the run's length before shortening it |
| Answer boxes (Class 5 Science Q6, Urdu A Q3) | Old-style Word shapes (`v:rect`, `v:roundrect`) are skipped | Read an empty one as an answer box for that part |
| Working space (Class 4 Maths Q7-10, Q14) | Empty space is not text | Standard space, from the table below |
| Match question with words in one cell and one picture in the other (Junior 1 English Q9) | Not seen as a match | Words as a list beside a large picture, with a "check this" note |
| Pictures too small in tables | Always drawn 12 mm high | Medium in 2 or 3 columns, small in 4 or more; alone in a question, large |

**Standard space**, used only where the teacher's file gives none, and never for a choose, true/false, match or oral question:

| Question | Space per part |
|---|---|
| Maths sum (solve, find, add, convert) | Blank working space, 25 mm |
| Maths word problem | Blank working space, 45 mm |
| Short answer | 2 lines |
| Essay, story, letter, application | 12 lines |

All parts of one question get the same number of lines (the most any part had). The teacher can change it in the editor.

**Done when:** all 31 papers are printed beside their originals and looked at one by one, with a list of any difference left.
The six cases above become tests.

### Step 1 result (2026-12-08)

All 31 papers were looked at beside their originals. 309 questions, 31 of 31 pass the print check; 44 questions carry a
"check this" note, up from 20, because drawn shapes and covered pictures used to be lost without one. Tests: the end of
`test_paper_docx_rules.py`. Also done: the match dots now print beside the words instead of under them, for every paper.

Differences left:

| Difference | Where | Note shown to the teacher |
|---|---|---|
| Something in Word covers part of a picture; we show the whole picture, which can give away an answer | Junior 2 GK Q4, Q5, Q7; Junior 2 English Q6, Q7; Junior 1 Maths Q1; Junior 1 English Q7 | Yes |
| Shapes drawn in Word (circle, star, arrows) are not copied | Junior 2 Maths Q5; Junior 2 English Q4; Junior 2 Urdu Q2; Junior 1 Urdu Q3; Play Group Maths Q2 | Yes |
| Questions pasted as a picture stay a picture, so their marks are not counted | Class 4 Science; Class 5 Maths; Play Group Maths Q3 to Q8 | Yes, except Play Group Maths Q4 to Q8 |
| Match laid out in an unusual way stays a table or a list | Class 3 GK Q7; Junior 2 Maths Q8; Play Group Urdu Q5 | Yes |
| "Q10. a. ..." : its first part becomes the instruction | Class 5 Maths Q10 | Yes |
| One clip-art picture cannot be read and prints as an empty box | Class 1 Urdu Q10; Junior 2 English Q6 | Yes, at the top of the review |
| Empty columns used as spacing stay as columns | Class 3 GK Q6; Junior 1 English Q2; Class 4 Maths Q5, Q6 | No |
| Three-line handwriting rows print as ordinary table rows | Play Group and Junior papers | No |
| A large picture can move to the next page and leave the first one mostly blank; a table or match can split over two pages | Junior 1 Maths; Junior 2 Urdu; Class 5 Maths | No (printing, all papers) |

## Step 2: English PDFs read without AI

New `paper_pdf_rules.py`: PDF -> the same lines and tables the Word reader gives -> the Word rules from step 1. So a PDF
comes out in the same uniform format.

| PDF | Read by |
|---|---|
| Real text, English (typed, exported or made by an AI) | Our code, free |
| Real text, Urdu | AI. The letters are missing inside the file |
| English and Urdu mixed | AI, for the whole file |
| Scan or photo | AI |

The server chooses; the teacher does not. "Read with AI" shows on the review of a free reading, as for Word. If our code
finds no question, the teacher gets a message and that button; AI is never used (and paid for) silently after a free reading.

Seen in the trial, to be solved here:
- A blank is a drawn line, not text: put `____` where it sits, but not for underlined headings or table borders.
- Marks printed as a bare `5` at the right edge (Class 3 English A).
- Choices written `(1) Wind (2) Moon` under a part numbered `1.` (Class 4 Social Studies).
- The office marks box, page headers and page numbers must be left out.
- Pictures are cut from the page. Equations in PDFs come out as plain text: the question gets a "check this" note.

**Done when:** the three English PDFs (Class 3 English A, Class 5 English A, Class 4 Social Studies) are read with every
question and 50 marks. Second check: the English ones of our 31 Word papers, saved as PDF, give the same questions and marks
as the Word files. Importing the three into Branch 1 is a separate step that needs approval.

### Step 2 result (2026-12-08)

Built: `paper_pdf_rules.py`, tests in `test_paper_pdf.py`. `group-status` now says `free` for a page read, or tried, without AI.

| Check | Result |
|---|---|
| The three English PDFs | Class 3 English A 11 questions, Class 5 English A 10, Class 4 Social Studies 5; 50 marks each |
| Word papers saved as PDF | 16 of 31 are read free; 15 of them give the same questions and marks as the Word file. Junior 1 English lacks Q10, which Word leaves out of its PDF. The other 15 have Urdu or pages that are pictures, so they go to AI |

Differences left, against the Word file: a match or a table drawn without borders becomes separate pictures and words; sums
(Class 4 Maths Q1, Q5, Q6) are kept as printed, with a "check this" note; a long choice that wraps is kept as printed.

## Step 3: "Read with AI" is grey when there is no credit

Our key cannot ask Google for its balance, so the server remembers a refusal.

- Gemini answers 401, 402 or 403 -> the cache keeps "AI is off" for one hour, for all schools. "Busy" (429, 5xx) does not count.
- While off, "Read with AI" is grey: "AI reading is not available right now."
- A file that needs AI (Urdu or scanned PDF) is refused at upload with that message and "Upload the Word file if you have it."
  Word and English PDFs go on working.
- After an hour the button comes back; the next real use tests it. A success clears "off" at once.
- **Check now** for the super admin: one tiny Gemini request, then on or off. For use after a top-up.
- If the cache is lost, the button is on. A teacher then sees one error; nothing else breaks.
- Photo scan keeps its own path and backup reader; it is not blocked.

**Step 3 result (2026-12-08).** Built: `paper_ai_status.py`, `paper-uploads/ai-status/`, tests in `test_paper_pdf.py`
(`TestNoCredit`). "Check now" is on the super admin Overview tab. A server with no Gemini key counts as off.

Not in this plan: a monthly AI limit per school (needs a database change).

## The six surfaces

1. **Web app.** Step 1: none. Step 2: the waiting text and the hint under the file box. Step 3: grey button in `BlockScanReview`
   (single and several-file upload), message on the upload form, "Check now" on the super admin page.
2. **Mobile view.** Same pages, checked at 375 px: the grey button and its reason must wrap, not overflow.
3. **Mobile app.** `WordPaperScreen` and `BlockScanReview`: the same three changes, except "Check now" (web only: super admin
   work). An older APK keeps working: it just gets the message when it tries.
4. **Docs.** `API_ENDPOINTS.md` (AI status, check now), `WORD_PAPER_WITHOUT_AI_PLAN.md`, `PAPER_IMPORT_IMPROVEMENTS.md`,
   `MOBILE.md`, `MOBILE_QA.md`, `ENV_AND_DEPLOYMENT.md` (new package).
5. **User guide.** Upload steps: which files are free, why a paper looks different after upload (one format for the whole
   school), what the grey button means. No new video.
6. **Landing site.** One line on the Paper Builder feature: upload a Word or PDF paper and get it back in your school's own
   format.

## Order

| | Work | Can be used alone |
|---|---|---|
| 1 | Uniform format, checked on 31 papers | Yes, and should go before the first deploy |
| 2 | English PDFs free | After step 1 |
| 3 | Grey button | Yes |
