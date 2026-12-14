# Delete safeguards plan (2026-12-14)

**Status (2026-12-14):** built, uncommitted. Approved, and the model changes were signed off. Not yet done: applying the
migrations to Supabase (your call), deploying, and checking it in a browser.

### What was built
- Step 0, read on Supabase: the student delete trigger is installed. `examinations 0047` and `academic_sessions 0020` (the 8 Dec fix) are
  **not recorded** there. The 8 Dec code is on `origin/main`, and Django checks RESTRICT from the code, so terms are still
  protected wherever that code runs; the migrations only need recording.
- New migrations, all confirmed as no SQL with `sqlmigrate`: `academic_sessions 0021`, `examinations 0048`, `finance 0037`,
  `hostel 0002`, `inventory 0002`, `transport 0005`.
- Exam message as built: *"Math Test has marks for 34 students, so it can't be deleted. Clear its marks first."*
  On the web, an exam with marks shows **Clear marks** in place of Delete (admin and principal). If the server still refuses a
  delete (marks of a student who left), the Clear marks dialog opens.
- Phone app: no change needed. The discount, route, stop and item screens already show the server's message.
- Tests: `core/test_delete_safeguards.py` (27) + `core/test_restricted_delete.py` pass. The 30 related existing test files
  pass, apart from 11 failures already listed in `docs/PHASE5_KNOWN_FAILURES.md`. Web: `ClearMarksModal.test.jsx` (3),
  plus the accounts, routes and inventory page tests, pass. `vite build` passes.

## Why

On 2026-12-01 a principal deleted a school's terms and added them again to put them in a new order. Exams
were set to be deleted with their term, so the 1st Term exams and every mark in them went too. Students,
attendance and fees survived because they are not linked to a term. The 8 Dec fix (`389ac826`) blocks deleting a
term, academic year or exam type that still has exams.

A scan of every delete chain (2026-12-14) found more places where one delete quietly takes real
records with it. This plan closes them the same way.

## The rule we follow everywhere

- **Block, don't wipe.** A setup record (section, account, discount, route, item...) that still has records
  hanging off it can't be deleted. The user is told what is in the way and what to do instead, which is usually
  "mark it inactive". Every model below already has an `is_active` switch.
- **Use the model rule `RESTRICT`**, like the 8 Dec fix. Then a delete from the web, the phone, Aura or a script
  is refused the same way, and deleting a whole school still works. Where the block depends on the data (for
  example "has marks"), add a check in the view.
- **One message format**, produced by `core.views.restricted_delete_message`. For example: *"Class 5-A has 3 exams, so it can't be
  deleted. Mark it inactive instead."* We only add names to `RESTRICTING_RECORDS` and set a `restricted_delete_hint` per view.

## Step 0: check what is live (read-only, before any build)

1. Check that migrations `examinations 0047` and `academic_sessions 0020` (the 8 Dec fix) are applied on Supabase.
2. Check that the database-level student delete guard (`students 0017`) is installed on Supabase.

These are read-only queries. If either is missing, applying it is your call.

## What changes, in order of risk

### 1. High: class section (session class) delete

Today, deleting a section deletes its exams, marks, saved report cards, timetable and teacher assignments. There
is no check, and the Classes page has a Delete button for it.

- `Exam.session_class`: CASCADE → **RESTRICT**.
- `SessionClassViewSet.restricted_delete_hint = 'Mark it inactive instead.'`
- Also block it while students are enrolled in the section. `StudentEnrollment.session_class` is SET_NULL today, so
  their placement is silently lost. Add a view check that refuses the delete with a count of the students.
- The timetable, class subjects and teacher assignments of an empty section may still go with it. They are setup
  and get rebuilt anyway.

### 2. High: exam and exam group delete when marks exist

Today a published exam with marks can be deleted (single, bulk, or through its exam group), and the
marks go with it.

- Add a view check in `ExamViewSet.perform_destroy`, `ExamViewSet.bulk_delete`, `ExamGroupViewSet.perform_destroy` and
  `ExamGroupViewSet.bulk_delete`. If any mark is entered (a number or "absent"), refuse with 409. Example: *"Math Test has
  marks for 34 students, so it can't be deleted. Clear its marks first."*
- Bulk delete is all-or-nothing. If any chosen exam has marks, nothing is deleted, and the message names the exams that hold marks.
- Exams with no marks (drafts, date sheets only) can still be deleted as now.
- **Decided (2026-12-14):** clearing all marks is the deliberate way out. Clear the marks first, then the exam can be deleted.
- **New action: Clear all marks** (nothing like it exists today; marks can only be removed one at a time).
  - `POST /api/examinations/exams/{id}/clear_marks/` with body `{"confirm_name": "<exam name>"}`. It is refused unless the
    name matches exactly.
  - School admin and principal only, not teachers or managers.
  - Writes an `AdminActionLog` entry (`clear_marks`) with the exam and the number of marks removed, so there is a record of who wiped what.
  - Works on one exam at a time, never in bulk.

### 3. Medium: money and history

| Delete | Lost today | Change |
|---|---|---|
| Bank/cash account | All transfers in and out. Payments and expenses lose their account | `Transfer.from_account` / `to_account` → RESTRICT. A view check also refuses while any fee payment, expense or income uses it. Hint: "Mark it inactive instead." |
| Discount / scholarship | Every student's assigned discount | `StudentDiscount.discount` / `scholarship` → RESTRICT. Hint: "Turn it off instead." |
| Monthly / annual fee category | Students' fee sign-ups for it | `StudentFeeEnrollment` links → RESTRICT. Hint: "Mark it inactive instead." |
| Transport route / stop | Student assignments and transport attendance | `TransportAssignment.route` / `stop` and `TransportAttendance.route` → RESTRICT. |
| Inventory category / item | Stock movements and item hand-outs | `StockTransaction.item`, `ItemAssignment.item` → RESTRICT. A category with such items is then blocked too. |
| Academic year with no exams/students yet | Its sections, discounts, hostel and transport assignments | `SessionClass`, `StudentDiscount`, `HostelAllocation`, `TransportAssignment` `.academic_year` → RESTRICT. |

### About the model changes (needs your sign-off)

In Django 5.2, `RESTRICT` is checked by Django itself, not by a database constraint. So these migrations should
change no SQL. I will confirm that with `sqlmigrate` for each one before asking you. They still count as schema changes
under the CLAUDE.md rule. Applying them to Supabase is done by hand and is your call, as usual.

## The six surfaces

### 1. Web app
- `ClassesGradesPage.jsx`: change the section delete text from "cannot be undone" to say that a section with exams or students
  can't be deleted, and point to the inactive switch. Show the server's message when a delete is refused (the
  `onError` already shows `detail`).
- `ExamsPage.jsx`: change the single, bulk and group delete texts to say *"Exams with marks can't be deleted."* Show the 409 message.
- `ExamsPage.jsx`: add a **Clear all marks** item to each exam's actions (admin and principal only). It opens a red dialog: *"This removes
  all N marks in Math Test. It can't be undone. Type the exam name to confirm."* Delete stays a separate step.
- `AccountsPage.jsx`, `DiscountsPage.jsx`, fee category screens, `RoutesPage.jsx`, inventory pages: check that each
  refused delete shows the server message, not a generic "Failed".

### 2. Mobile view (phone browser)
The same pages and dialogs. Only text changes, no layout change. The card system is not touched, so there's nothing
extra beyond checking that the longer messages wrap in the confirm dialogs on a narrow screen.

### 3. Mobile app (Expo)
- Screens that delete these records: `DiscountsScreen.tsx`, `RouteFormSheet.tsx`, `inventory/ItemsScreen.tsx`. Check that each
  shows the server's `detail` on a 409. Exams and sections have delete calls in `services/api.ts` but no screen
  uses them, so no change there.
- **Clear all marks** stays web-only, in line with the earlier decision that bulk and destructive admin tools stay on the web. A refused
  exam delete on the phone (none exists today) would only need the server message.
- Server-side change only, so no new APK is needed for the safety itself. Message fixes ride on the next APK.

### 4. Docs
- `docs/API_ENDPOINTS.md`: note the new 409 replies on the affected delete endpoints.
- `docs/BACKEND_APPS.md`: note the RESTRICT links.
- `CLAUDE.md` (conventions): add one line saying a new link from a record that holds student, money or marks history to a
  setup record uses `RESTRICT`, not `CASCADE`.

### 5. User guide
- Add one line to the guide steps for classes/sections, exams, accounts, discounts, routes and inventory, as was done for
  terms: *"A ... that has ... can't be deleted; mark it inactive instead."*
- Exams guide: one new step for **Clear all marks** (who can use it, the typed-name confirm, then delete).
- Guide videos: no re-record. Only the wording of the confirm dialogs changes, and only when a delete is refused.

### 6. Landing site
Not needed: no feature or screenshot on the marketing site shows deleting.

## Tests

- Extend `core/test_restricted_delete.py` (shared `seed_data`, no new schools). For each item above, check the delete is refused with
  the right message and the records survive, and that a script delete raises `RestrictedError`.
- Exams: no marks → deletes; any mark → 409 (single, bulk, group); bulk with a mix → nothing deleted.
- Clear all marks: wrong name → refused, nothing removed; teacher or manager → 403; right name → marks gone, log written,
  and the exam can then be deleted.
- Check that deleting a whole school still works (super admin).
- Run only the new and touched test files while building, and the full backend suite once at the end.

## Order of work

1. Step 0 checks (read-only).
2. Item 1 (sections) and item 2 (exams), with tests.
3. Item 3 (money and history), with tests.
4. Web and phone message checks, docs, guide lines.
