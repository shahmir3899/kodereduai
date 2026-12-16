# Manager: view-only Results and Report Cards

Status: **built 2026-12-16, not committed.**

## Goal

A Manager can open **Results** and **Report Cards** on web and phone, and can download report cards:
one student's PDF, or the whole class as a ZIP. A Manager cannot change anything on either page.

| Can | Cannot |
|---|---|
| See ranked results, pass/fail, grades and every subject's marks, for all classes | Enter, change or delete marks; open Marks Entry or Assessments |
| Read subject and overall comments | Write, edit or regenerate comments, or start / stop an AI comment run |
| See a student's report card, including its attendance summary and teacher ratings | Change promotion status, issue date or signature captions |
| Download one card (PDF) or the whole class (ZIP) | Announce or withdraw results |

Results that are not announced yet are shown too, with the same "Draft" label other staff see.

## 1. Server

- `core/permissions.py`: new class `CanViewExamResults` (admins, teachers, MANAGER; read requests only).
  `CanViewStudentData` stays as it is, because attendance, marks and marks entry also use it.
- `examinations/views.py`: use the new class on two reads only: the exam `results` action and
  `ReportCardView` (GET). The bulk download makes one `report-card/` call per student, so it needs
  no new endpoint.
- Not changed, so still refused: `marks-missing`, `marks-roster`, `marking-scheme`, `StudentMarkViewSet`,
  `report-card/meta` and bulk meta (both stay on `CanViewStudentData`).
- **Close a gap:** the server lets a MANAGER edit, regenerate and bulk-generate comments today
  (`_comment_target`, `_assert_can_bulk_generate_comments`). Remove MANAGER there.
  `_can_manage_exam_scope` must keep MANAGER, since the Paper Builder uses it, so the subject-comment
  check goes inside `_comment_target`.
- Remove the unused MANAGER branches in the two report-card meta views, so the code says what happens.
- No migration. No database change.

## 2. Web app

- `App.jsx`: new `ExamResultsRoute` guard (admins, teachers, manager) on `/academics/results` and
  `/academics/report-cards`. `StudentDataRoute` stays on the attendance pages.
- `navigationConfig.js`: show Results and Report Cards to managers.
- `ResultsPage.jsx`: for a manager, hide the AI comments box, skip its job request, hide Edit / Write /
  Regenerate, and hide the "generate comments" tip. Comments stay readable.
- `ReportCardPage.jsx`: take `isManager` out of `canEdit`. That hides "Edit details" and "Class bulk edit".
  "Download PDF" and "Download all" are not tied to `canEdit`, so they stay.

## 3. Mobile view (phone browser)

Same pages, already responsive. Check both at 375px as a manager: no empty gap where the hidden buttons
were, and the bulk progress bar fits.

## 4. Mobile app

- New `app/(manager)/results.tsx` and `app/(manager)/report-cards.tsx`, using the shared screens with a new
  `readOnly` prop; report cards also get `canBulk`.
- `ResultsScreen`: `readOnly` hides the AI comments card and the comment buttons.
- `ReportCardScreen`: `readOnly` hides "Class print details", the edit controls for promotion, issue date and
  captions, and the comment buttons. "Share report card PDF" and "All report cards as ZIP" stay.
- `CommentTools.tsx` (`CommentRow`, `StudentComments`) gets the same `readOnly` prop.
- `navConfig.ts`, `routes.ts`, `(manager)/_layout.tsx`: menu entries, routes and titles.
- Needs a new APK.

## 5. Docs

`API_ENDPOINTS.md` (who may call results and report-card), `BACKEND_APPS.md` (new permission class),
`FRONTEND_PAGES.md`, `MOBILE.md`.

## 6. User guide

- Edit `userGuide.json` and `generate_user_guide.py` by hand, with the same text. Do not regenerate: the JSON has later
  edits the generator does not have, and running it would lose them.
- 6.5 Results: say that a manager can view only, and that comments and Announce are for admins and teachers as
  they are today.
- 6.6 Report Cards: add the "Download all" step, which is missing for everyone.
- Check that 6.5 and 6.6 appear for a manager, and that 20.3 (AI comments) stays hidden.
- Videos: no new recording. The steps on screen are the same.

## 7. Landing site

Not needed. It lists Manager only as one of the roles and does not say what each role can open.

## Managers with finance access

They have the same role, so the server and the web include them. On the phone they get a separate finance
app layout with no Academics section (decided 2026-10-28). This plan leaves that layout alone, so they use the web.

## Aura (the assistant)

Aura's `get_report_card` tool is already offered to managers and only fails because the server refuses them. Once
the server allows it, Aura will also read a single student's report card to a manager. That matches what they can open
themselves, so no change is needed. Aura's other marks and results tools stay admin and teacher only.

## Tests (only new and touched files)

- **Server:** manager gets 200 on `results` and `report-card`; 403 on marks, marks roster, report-card meta (single
  and bulk), comment edit / regenerate / generate, and attendance records. Staff and driver still get 403. A manager
  cannot read another school's exam or student. Teacher and admin can still edit comments.
- **Web:** manager sees both menu items; no edit or generate buttons; both download buttons present.
- **Phone:** menu and route tests; `readOnly` hides the edit controls and keeps the ZIP button.
- **Browser check as a manager:** open both pages, download one PDF and one class ZIP.

## Order and release

1. Server and its tests. 2. Web. 3. Phone. 4. Guide and docs. 5. Browser check.

Deploy the server first, then upload the web, then build the APK. The other way round, managers would see pages
that only show errors.

`examinations/views.py` already has uncommitted work (exam class names and order). Commit that first, so the two
changes stay separate.
