# Announce Results and decimal marks: plan

Status: **all four steps built 2026-12-15, uncommitted.** The new count is right for all 61 live exams, and the missing list
agrees with it (read-only checks). The 55 marks tests pass on SQLite, and the small website and phone tests pass. Still owed:
the count test on PostgreSQL 17.6 (SQLite and 17.12 do not have the problem), a browser check and a phone check. One change
from the text below: a third decimal or a mark over the maximum is shown at once, not on leaving the box (only a lone dot,
the start of .5, waits).

## Goal

1. Announce Results opens for every class whose marks are complete.
2. When it is off, the screen says exactly what is missing.
3. Any decimal mark can be typed and is saved exactly as typed: 2.1, 2.25, 2.5, 2.7.
4. Nobody removes a student's question marks by accident.

## What is wrong today

| # | Problem | Website | Phone | How we know |
|---|---|---|---|---|
| 1 | The exam list counts marks wrongly when it lists several classes, so Announce stays off for complete classes | Yes | Yes | Live data: wrong for 24 of 61 active exams; 5 complete classes blocked |
| 2 | Announce is greyed out without saying which subject or student is missing | Yes (only a count) | Yes (only a count) | From the code |
| 3 | `2.` and `.5` are refused | No | Yes | Tried on the phone's check |
| 4 | A comma (`2,5`) is refused by question; more than 2 decimals are rounded without saying so | Yes | No | From the code |
| 5 | Changing a total in Total only deletes that student's question marks; the warning does not show the old and new totals | Yes | Yes | From the code. In Branch 1 Class 1 General Knowledge, 10 of 25 students have a total but no question marks (probable cause, not proven) |

Blocked now: Branch 1 Junior 1, Class 1, Class 4. Branch 2 Junior 2, Class 1.

**Cause of 1.** `_annotate_marks_completion` (`backend/examinations/views.py`) joins "is in the class" and "is in the
section" with OR in one query. PostgreSQL then keeps the first exam's student list and reuses it for the other exams.
One exam alone is counted correctly. It came with the 2026-12-14 change that stopped counting students who have left.

## Decisions for you

1. **Decimal places.** Suggested: any decimal, up to 2 places (2.1, 2.25, 2.75). The database stores 2 places. A third
   place (2.125) shows "Use at most 2 decimals" instead of being rounded silently.
2. **Total only, for a student marked by question.** Suggested: still allowed, with a clearer warning (Step 4). The
   alternative is to lock that total until the question marks are cleared.

## Step 1: correct the count (server)

- Count class exams and section exams in two separate queries and pick one per exam. No OR across tables. Already tried
  on live data, read only: right for all 61 exams.
- A comment there says why, so the two are not merged again.
- This also corrects "Announce ready classes", which skips complete classes today, and Aura's exam status.
- No migration, no change to what the server sends.

## Step 2: say what is missing

**Wording, the same on website and phone**

| Class | Line | Button |
|---|---|---|
| All marks in | Ready to announce | On |
| Some missing | 12 of 130 marks missing · **See what's missing** | Off |
| None entered | No marks entered yet | Off |
| No subjects | No subjects in this exam | Off |
| No students | No students in this class | Off |
| Announced | Results announced | Withdraw |

- **See what's missing** lists each unfinished subject: "Mathematics: 3 students left (Ali, Sara, Zain)". A student with
  some questions blank reads "Ali (2 questions blank)". At most 5 names per subject, then "and 4 more".
- For an exam group, the line under the button names the classes: "Ready: Class 1, Class 4. Not ready: Prep, Class 5."
- The button is clearly grey when off, and its reason is always visible text, not a tooltip.

**Server:** one new read-only address, `GET /api/examinations/exams/{id}/marks-missing/`. It is called only when someone
taps the link, so the list does not get slower. It uses the same student list as Step 1, so the two can never disagree.
It follows the same access rules as the marks themselves: a teacher sees only their own sections.

## Step 3: all decimal marks

One rule everywhere (Total only and By question, website and phone):

| Typed | Saved as |
|---|---|
| 2.1 / 2.25 / 2.7 | the same |
| .5 | 0.5 |
| 2. | 2 |
| 2,5 | 2.5 |
| 2.125 | not saved: "Use at most 2 decimals" |
| above the maximum | not saved: "Max 5" |

- The box keeps what is being typed (`2.` while typing 2.7) and shows no error until the person leaves it.
- Totals are added exactly and never rounded: 2.1 + 2.7 = 4.8.
- The server already stores these. Only its silent rounding of a third decimal changes to the message above, so an old
  app or Excel behaves the same way.

## Step 4: protect question marks

In Total only, a student marked by question shows "By question: 48.5" under the box. Changing that total and saving asks:

> **Delete question marks?**
> Ali: 48.5 → 49. Sara: 46.5 → 47. Their marks for each question will be deleted and cannot be brought back.
> You don't need to round: 48.5 is fine as a total.
> **Keep question marks** / **Delete and save totals**

- The last line shows only when an old total has a decimal.
- "Keep question marks" puts the old totals back for those students and saves nothing. The other changes stay on screen.
- The question marks already missing in General Knowledge cannot be restored by this. Their totals are correct as saved.

## The six surfaces

1. **Web app.** `ExamsPage.jsx` (Step 2), `MarksEntryPage.jsx`, `questionMarks.js`, `QuestionMarksGrid.jsx` (3, 4),
   `services/api.js`.
2. **Mobile view.** The same texts at 375px: the missing list opens under the class card with no sideways scroll. The
   Total only card gets the decimal keyboard.
3. **Mobile app.** `ExamGroupsScreen.tsx`, `ExamsAdminScreen.tsx`, `services/examGroups.ts`, `services/examsAdmin.ts`
   (2); `services/marksEntry.ts`, `services/questionMarks.ts`, `MarksEntryScreen.tsx`, `QuestionMarksCard.tsx` (3, 4).
4. **Docs.** `API_ENDPOINTS.md` and `API_RESPONSES.md` (new address), `FRONTEND_PAGES.md`, `MOBILE.md`, this file.
5. **User guide.** 6.4 Enter Marks: decimals, and the warning. 6.5 Announce Results: "See what's missing". No video is
   recorded; `ch6-step-4-enter-marks` is already on the re-record list.
6. **Landing site.** Not needed: a correction, not a new feature to advertise.

## Tests and checks

- **Server:** a group with a complete class, a partly marked class and a section exam, all counted in one list; a student
  who left; a student admitted later; announce-all announces every complete class; `marks-missing` agrees with the count
  and respects a teacher's sections; decimals 2.1, 2.25, 2.7, .5 and 2.125.
- **The automatic tests use SQLite, which does not have this PostgreSQL problem**, so they would have passed with the bug.
  The list test is therefore also run once on a local Docker PostgreSQL 17: it must fail with the old query and pass
  with the new one.
- **Live data, read only:** repeat the 61-exam comparison before the deploy.
- **Website and phone:** tests for the decimal table, the wording table and the old → new warning.
- **Browser:** website at desktop and 375px, and the phone app in the browser, on the scratch database only.

## Working alongside MARKS_ENTRY_PARITY_PLAN.md

That plan changes the same marks entry files (only changed rows are saved, errors under each box, unsaved-marks warning).
To avoid two sessions overwriting each other:

- Steps 1 and 2 touch no marks entry file and can be built at any time.
- Steps 3 and 4 are built **after** its Batch A, in the same session if possible. Its "error under the box" then shows the
  messages from Step 3.
- Its "awaiting marks" rule on the dashboard reads the count from Step 1, so **Step 1 must be live first**.

## Release order

1. **Step 1:** backend deploy on its own. Fixes the button on website and phone at once, no new APK. Then check the five
   classes on the Exams page (nobody's results are announced by the deploy).
2. **Steps 2 to 4:** backend deploy first, then the website upload, then one new APK shared with the other pending work.
   Older apps keep working.
