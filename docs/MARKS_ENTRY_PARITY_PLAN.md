# Marks Entry, website and phone: plan

Status: **approved and built 2026-12-15, not committed.** Both suggested choices were accepted, and Announce results was added.

## Goal

1. The website must never save the wrong marks or wipe saved ones.
2. Marks Entry works the same way on the website and the phone, except where a small screen is the wrong place (Excel,
   setting up questions).
3. "Enter marks" links open the exam they belong to, and are shown for exams that still need marks.

## What is wrong today

| # | Problem | Website | Phone | How we know |
|---|---|---|---|---|
| 1 | After changing subject, the old subject's marks show until the new ones load; Save puts them in the new subject | Yes | No | Reproduced in a test |
| 2 | If saved marks fail to load, the boxes are blank with no error; Save wipes the saved marks | Yes | No | Blank boxes reproduced; the save from the code |
| 3 | Save sends every student, so it can undo what someone else entered meanwhile | Yes (and may start from marks up to 2 minutes old) | Yes, but it starts from fresh marks | From the code |
| 4 | No warning when leaving with unsaved marks | Yes | No | From the code |
| 5 | A mark above the maximum is refused only after Save, and the typing can be lost | Yes | No | From the code |
| 6 | Exams of another section are listed | Yes | No | From the code; no live exam is for one section yet |
| 7 | Dashboard "Enter marks" link does not choose the exam | Yes | Yes | From the code |
| 8 | Teacher dashboard counts and links exams whose results are **already announced** as "awaiting marks", not the ones that need marks | Yes | Yes | From the code |
| 9 | User guide says marks can be edited "until the results are published"; nothing enforces or mentions that when saving | Yes | Yes | From the code |

## Decisions (both accepted 2026-12-15)

1. **Marks of an exam whose results are announced.** Suggested: still allowed, but a yellow note says "Results are
   already announced. Changes show to parents at once." (A lock would mean withdrawing results to fix one typing
   mistake.) The guide is corrected to match.
2. **Excel and setting up questions stay on the website only.** Suggested: yes.

## Build order

- **Batch A, website safety (problems 1 to 5).** Can go live alone, first.
- **Batch B, links and lists (6 to 9),** website and phone.
- **Batch C, missing features** on each side.

## 1. Web app

Files: `frontend/src/pages/examinations/MarksEntryPage.jsx`, `questionMarks.js`, `QuestionMarksGrid.jsx`,
`pages/teacher/TeacherDashboard.jsx`, `ExamsPage.jsx`.

**Batch A**
- Saved marks, students and questions no longer fall back to the previous subject's data (`keepPreviousData` removed from
  these queries). Marks are read fresh each time a subject is opened (`staleTime: 0`, as on the phone).
- The grid is built once per subject. Later data updates it only while nothing typed is unsaved.
- If marks or students fail to load: an error with **Retry**, and no grid and no Save button.
- **Save sends only the rows that changed** (Total only view; By question already does this). Save is off when nothing
  has changed.
- Each wrong mark shows "Max 50" or "Enter a number" under its box, and Save is off until it is corrected.
- Rows the server refuses keep what was typed and stay unsaved; the message names the students.
- Changing class, exam type, exam or subject with unsaved marks asks first. So do closing the tab and clicking a link to
  another page. The browser's Back button is not covered: the site's router does not support it.
- An Excel upload counts as unsaved marks, so the same checks apply to it.

**Batch B**
- Exam list: whole-class exams and the chosen section's own, not another section's.
- `?class=&type=&exam=` in the address opens that exam, once (the same names the phone uses). With only `exam`, the page
  looks up its class and type.
- Exams page: an **Enter marks** button on a single exam, and on each class of a group.
- Teacher dashboard: "awaiting marks" counts exams that have started, are not announced and are not fully marked
  (`marks_entry_complete`, already sent by the server). The link shows on those exams.
- The "results already announced" note (decision 1).

**Batch C**
- The counts line: entered, absent, to do, failing.
- A remarks box when marking by question. Today remarks already saved are kept but not shown there.

Not planned: saving each student automatically by question. On a computer the whole class is one sheet, and one Save is
what people expect.

**Announce results (added at approval)**
- Once an exam is picked, a line shows how many of its marks are in across **all** its subjects ("96 of 120 marks
  entered") and, for admins and principals only, an **Announce results** button.
- The button opens when every mark is in and nothing typed is unsaved. It asks first, then announces that one exam for
  that class; other classes of the same exam are not touched. Parents and students are notified, as today.
- Once announced, it shows "Results announced". Withdrawing stays on the Exams page.
- Teachers and everyone else see the counts but no button. The server already refuses them.
- Server: announcing an exam that is already announced no longer sends the notification again.

## 2. Mobile view (website on a phone browser)

- The error under each box, the counts line, the remarks box and the announced note are built for 375px too, in the
  existing card layout.
- The card's mark box also gets the green/red pass/fail colour the wide table has.
- Checked at 375px: no sideways scroll, Save reachable.

## 3. Mobile app

Files: `mobile/components/exams/MarksEntryScreen.tsx`, `services/marksEntry.ts`, `services/teacherDashboard.ts`,
`app/(teacher)/dashboard.tsx`.

- **Batch A:** Save sends only changed rows (problem 3).
- **Batch B:** the dashboard link sends class, type and exam, and the screen accepts an exam alone. It must also work when
  the Marks tab is already open, because tabs stay loaded, and must ask first if marks are unsaved there. "Awaiting marks"
  uses the same rule as the website. The "results already announced" note.
- **Batch C:**
  - Admins can enter marks for a past session: the screen follows the year chosen at the top instead of always the current
    one, with a clear "Past session" note. Teachers stay on the current year, as everywhere in the app.
  - The exam date next to Total and Passing.
- **Announce results:** the same line and button as the website, in the admin app only (admins and principals).
- Excel and setting up questions stay on the website (decision 2).

## 4. Server

**No database change and no new endpoint.** Saving some of the students is already accepted. To confirm while building:
results and report cards treat "no record" and "a blank record" the same, since blank rows will no longer be created.
The completeness count already does.

## 5. Docs

- `docs/FRONTEND_PAGES.md`: Marks Entry row (address parameters, only changed rows sent).
- `docs/MOBILE.md`: Marks Entry paragraph, and the dashboard rule.
- `docs/API_ENDPOINTS.md`: `bulk_entry` may carry some of the students; the others are left alone.
- This file: status.

## 6. User guide

- Section 6.4 "Enter Marks": the "until the results are published" line corrected; unsaved-marks warning; the Enter marks
  button on an exam; remarks by question; past sessions on the phone.
- Video `ch6-step-4-enter-marks` is already on the re-record list (`GUIDE_VIDEO_REFRESH_PLAN.md`). Note there that it
  should wait until this is deployed. No video is recorded as part of this work.

## 7. Landing site

Not needed. It already lists marks entry and marks by question, and no new feature is sold here.

## Tests and checks

- Website: new `MarksEntryPage.test.jsx`: old marks never show after a subject change; a failed load shows Retry and no
  Save; only changed rows are sent; a refused row keeps its typing; above the maximum blocks Save; the unsaved warning; the
  address opens the exam; another section's exam is hidden. `questionMarks` tests for the changed-rows rule.
- Phone: `marksEntry` tests (changed rows), `teacherDashboard` tests (awaiting marks), link parsing.
- Server: one test that saving some students leaves the others' marks as they were.
- Browser: website at desktop and 375px, then the phone app in the browser, on the scratch database only.

## Release

1. Website Batch A can go out as soon as it is built. It needs no server change.
2. Batches B and C go out with the next website upload.
3. The phone changes go into the same new APK as the Exam/Test work, so one APK covers both.
