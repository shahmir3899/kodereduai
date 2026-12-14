# Exams page: phone/web parity plan

Status: **approved and built 2026-12-14, uncommitted.** Open questions answered with the defaults: an announced exam's status is shown locked; the flat list stays as "All class exams"; Step 4 H stays web-only; no no-sections wizard. Found while building: the phone wizard already auto-extended the end date, so Step 4 G was only the new exam type. Tests: backend `examinations/test_exam_status_and_marks_count.py` (5) plus 31 existing exam tests; mobile `__tests__/examsParity.test.ts` and the exam suites (80); web DateSheetModal/grid (21). Browser-tested 2026-12-14 on the scratch SQLite servers (web 3100, Expo web 3000 -> backend 8100, school SEED_TEST_School_Alpha, admin and manager): web Status dropdown and locked line, save unchanged; phone tabs, pills, Papers, class -> Edit sheet, test publish/hide dates, announce (enabled only with every mark in) and withdraw, test subject date and times with the period following, Dates published / Results out filters, date sheet + Add day, wizard new exam type, manager read-only. Fixed while testing: the wizard did not select a new exam type (the server's create reply has no id; the phone now finds it by name), Papers sheet padding, web locked-line wording. Then fixed on the server (user approved): the exam-type create/update reply now includes `id` (`ExamTypeCreateSerializer`), so the web wizard selects a new type too (browser-checked; test in `test_exam_status_and_marks_count.py`). Not yet on a real phone.

## Why

On the same school (Focus, Branch 1), the phone's Exams screen and the web's Exams page seem to disagree. For example, the 2nd Term Exam shows as "Schedule: Published" on the web but "Scheduled" on the phone. Two things cause this, and neither is a data bug:

1. **"Published" means two different things.** On the web it means the date sheet is visible to parents and students (`schedule_published_at`). On the phone it is `Exam.status = PUBLISHED`, which means the results are out. The phone's Exams list never shows the date-sheet state.
2. **The lists have different shapes.** The web shows one card per exam group, with tests on a separate tab. The phone shows a flat list with one row per class exam, and tests mixed in.

The comparison also found one real bug and one loophole:

3. **The marks count can go over 100%.** The phone shows "152 of 144 marks entered" for Class 5, 1st Term. In `_annotate_marks_completion`, `backend/examinations/views.py:86`, the two counts measure different groups of students:
   - **Expected:** subjects × students *still actively enrolled* in that class.
   - **Entered:** marks for *any* student, including students who have since left.

   The same gap can also make an exam look "complete" when a current student is still missing marks. That opens the Announce gate too early.
4. **Raw Status dropdown.** Both the web Edit modal (`ExamsPage.jsx:2296`) and the phone Edit sheet let you set Status to "Published" by hand. That skips the announce step, which checks that marks are complete and notifies parents. The server accepts it because `ExamCreateSerializer` is used for update and lets `status` be written.

## Feature-by-feature comparison (web vs phone admin)

The comparison went page by page through the API calls and controls of each screen. "Same" means the phone calls the same endpoints and offers the same controls.

| Area | Web | Phone | Gap |
|---|---|---|---|
| Exams list | Group cards, plus a Tests tab; filters for year and Active/Inactive/All; weight %; term; class count; Schedule and Results pills; "Marks complete N/M"; partial-results warning | Flat list of class exams with one Status pill; tabs All/Upcoming/Marks/Published/Removed; the app's year only | **Yes**: items 1, 2 and Step 4 A-C |
| Group actions | Date Sheet, Papers, Publish (remaining) schedule, Announce (ready classes), Unpublish schedule and results, Delete | On the separate "Date sheets and publishing" screen: date sheet edit, PDF, Excel, publish/hide schedule, announce/withdraw, bulk delete | **Papers missing**; the "ready classes" counts are missing |
| Per-class row in a group | View, Edit, Publish/Unpublish schedule, Announce/Unpublish results, Reactivate, Delete | Publish/Hide, Announce/Withdraw in the group; Edit/Delete/Reactivate from the flat list | Parity, but split over two screens |
| **Tests (ungrouped exams)** | Own tab; per test: View, Edit, Publish/Unpublish schedule, Announce/Unpublish results, Reactivate, Delete; warning "No subjects — marks entry will not work" | Mixed into the flat list; **no publish-schedule and no announce/withdraw at all**, because the group screen only lists groups. The only route is the raw Status dropdown | **Yes, important**: Step 4 E |
| Test edit | Per-subject date and start/end time in the Edit modal (`testScheduleRows`) | Subjects editor sets marks only ("dates are set on the date sheet"), but a test has no date sheet | **Yes**: Step 4 E |
| Exam "View" | Subjects with date, time, total, passing **and paper state** | Manager read-only view: subjects, date, total, passing; no paper state | Paper state: Step 4 C |
| Date sheet | Table view and Calendar grid (date × class, tick subjects); "+ Add Date" to extend the period; remove an empty date row; set times; Excel and PDF; off days | Row list (date and times per subject and class); "same date for one subject, all classes"; trim first/last day; off days; Excel and PDF | **"+ Add Date" missing**: Step 4 F. Calendar grid: not needed on a phone (the "same date" tool covers the common case) |
| Exam wizard | Details, Classes, Date sheet, Preview; works with or without sections; creates an exam type inline; auto-extends the end date when there are more subjects than days | Same steps and endpoint; sections only; Sundays skipped; no inline exam type; no auto-extend | Small: Step 4 G |
| Bulk tests | Preview, then apply | Same endpoints | None |
| Marks entry | Grid; by-question mode; **Excel template download and upload**; **set up marking scheme** (marks by question) | Grid; by-question entry when a scheme exists (read only); absent; remarks | Excel and scheme set-up are web only. Proposed to keep it that way: Step 4 H |
| Results | Ranked list, class average, pass/fail, AI comments (generate, edit, regenerate, cancel job), comment source badge ("Older" etc.) | Ranked list, average, pass/fail, AI comments with the job card | Source badge only (minor): Step 4 H |
| Report cards | Enhanced/Traditional templates, multi-exam, class bulk edit, ZIP of all | Same templates, endpoints, bulk meta and ZIP | None |
| Exam types / grade scale | CRUD | Same endpoints | None |
| Academic risk | Own page | Insights screen (`useInsights` kind `academic`) | None |
| Teacher, parent, student | Exam schedule and results pages | Exam schedule and results screens for all three | None found (read-only, not compared line by line) |

## Steps

### Step 1: Server

- **Marks count (item 3).** In `_annotate_marks_completion`, count an entered mark only if its student is in the same group the expected count uses:
  - active enrollment in the exam's class and year, or in its section for a section exam;
  - admitted by the exam's last day.

  Do this with a nested `Exists` over `StudentEnrollment`: `student_id=OuterRef('student_id')`, with the exam's fields through `OuterRef(OuterRef(...))`. Then entered can never be more than expected, and "complete" means every current student has a mark. `_marks_entry_complete` and the serializer keep their formula, so only the input changes.
- **Status guard (item 4).** On update, refuse changing `status` *to* or *from* `PUBLISHED`. The reply names the right actions: "Use Announce Results / Withdraw Results". The other statuses can still be edited. The announce and withdraw endpoints keep working as they do today.
- **Tests** in `backend/examinations/tests.py`, using the shared seed data:
  - a student who left after the exam no longer pushes entered above expected;
  - an exam whose only "extra" marks belong to a departed student is not complete;
  - a PATCH to `PUBLISHED` is refused, and so is a PATCH from it;
  - a PATCH to the other statuses still works.

No schema change. No migration.

### Step 2: Web app (`frontend/`)

- `ExamsPage.jsx` Edit modal: remove "Published" from the Status dropdown. When an exam is already announced, show a read-only "Results announced" line in place of the dropdown, and point to Withdraw Results under More.
- No other web change. The web already shows the group view, the weight, the "Marks complete N/M" line and Papers.
- Update the Vitest file for this page if it checks the Status options.

### Step 3: Mobile view (web pages on a phone browser)

Not needed. The second screenshot is this view, and it already shows the group cards, Schedule/Results pills, "Marks complete" line and Papers. The only change is the Status dropdown from Step 2, which is the same modal.

### Step 4: Mobile app (`mobile/`)

**A. Same words as the web** (`services/examsAdmin.ts`, `ExamsAdminScreen.tsx`):
- Each class-exam row gets two pills:
  - **Dates:** "Dates published" or "Dates hidden", from `schedule_published_at`;
  - **Results:** "Results announced" or "Results pending", from `status`.

  These replace the single "Scheduled" / "Published" pill. The working statuses (In progress, Marks entry, Completed) stay as small text on the row.
- Filter tabs: rename "Published" to "Results out", and add "Dates published" (server filter `schedule_published=true`, already supported).
- Edit sheet: drop `PUBLISHED` from `EXAM_STATUSES` in the dropdown. An announced exam shows "Results announced" read-only, with an "Announce / Withdraw on the Date sheets screen" link.

**B. Group view first** (`ExamsAdminScreen.tsx`, `ExamGroupsScreen.tsx`):
- The Exams screen opens on two tabs, **Exams** and **Tests**, like the web:
  - **Exams** is the group list (the current `ExamGroupsScreen` cards, moved in). Each card has a "Classes (n)" expander, and tapping a class opens its Edit sheet as today.
  - **Tests** is the ungrouped exams (`ungrouped=true`) as the current flat cards.
- The current flat all-exams list stays behind a "All class exams" filter, for search and bulk delete. Removed exams stay reachable from there.
- Keep the `/(admin)/exam-groups` route working, since other screens and guide videos link to it. It opens the Exams tab.

**C. Missing details on the group card** (`ExamGroupsScreen` / `services/examGroups.ts`):
- The exam-type weight ("10%") next to the type. Requires adding `exam_type_weight` to `ExamGroupRow`; the server already sends it.
- Term and class count in the sub line.
- The line "Marks complete: 3/9 classes, ready classes can be announced now", and the warning when results are out for only some classes, naming the pending ones. Same rules as the web (`ExamsPage.jsx:1397-1463`), as pure functions in `examGroups.ts`.
- An "Announce ready classes (3 of 9)" label when only some classes are ready.
- A **Papers** button: a sheet listing each subject's paper state (Ready / Draft / Empty draft / No paper), from `GET /api/examinations/exam-papers/exam-status/?group=<id>`. Add `getExamPaperStatus` to `mobile/services/api.ts`. Roles the server refuses see no button.

**D. Manager (read-only) view:** same tabs and pills, with no actions.

**E. Tests tab actions.** This must ship together with the Status dropdown change; otherwise a test's results can't be announced from the phone at all.
- Each test card gets the same actions as the web:
  - Publish/Hide schedule (`publishExamSchedule` / `unpublishExamSchedule`, already in `useGroupPublishing`);
  - Announce/Withdraw results (`announceExam` / `unpublishExam`), with Announce disabled until marks are complete (`canAnnounce`).
- The "No subjects — marks entry will not work" warning.
- Test Edit sheet: add a date and start/end time per subject. These save through the same exam-subject update the web's test edit uses, so no server change is needed. Check the web's save path (`ExamsPage.jsx` around lines 1170-1195) and reuse it.

**F. Date sheet "+ Add date".** On `DateSheetScreen`, add a button that extends the group's period by one day at either end (`updateExamGroup` start/end, the same patch the trim buttons send). Also allow removing an empty day in the middle when the web does. The calendar grid is not ported.

**G. Wizard small gaps** (`ExamWizardScreen`):
- "+ New exam type" inside the type picker, using `createExamType`, which the Exam Types screen already uses.
- Auto-extend the end date when the chosen sections have more subjects than there are days, with a note, as on the web.
- Schools with no sections: currently an empty state. Proposed to leave it, saying "use the web". Few schools run without sections.

**H. Left on the web on purpose** (stated in `docs/MOBILE.md`, not built):
- Marks Excel template download and upload;
- marking-scheme set-up;
- the date sheet calendar grid;
- the comment source badge on Results.

**Tests (Jest):**
- `__tests__/examsAdmin.test.ts`: pills, filters, dropdown without Published.
- `examGroups.test.ts`: marks-complete line, partial-results warning, weight, ready-count label.
- A test for the paper-state mapping.
- Tests for test-card action rules and the test schedule payload.
- `examWizard.test.ts`: the auto-extend rule.

Most of this is JavaScript only. The Papers sheet uses existing UI parts, so **no new native module and no new APK** is required. It ships with the next OTA or APK.

### Step 5: Docs

- `docs/MOBILE.md`: Exams section, covering the tabs, the two pills, Papers, and the status guard.
- `docs/API_ENDPOINTS.md`: note that exam update refuses `status` to or from `PUBLISHED`.
- `docs/FRONTEND_PAGES.md`: Edit modal status note.
- This file: mark the steps done as they land.

### Step 6: User guide (`frontend/src/data/userGuide.json`, guide videos)

- "Step 3: Create an Exam" (around line 1213) says "You move it forward as marks are entered and results are published." Reword so it says results are published only with Announce Results, not by editing the status.
- The announce step (around line 1279) is fine as it is.
- Videos: the phone Exams video (if one is published for exams-manage) will show the old single pill. Re-record it after this ships, following the mobile video workflow. Per `no-video-after-each-phase`, don't record unless you ask. The web videos are unaffected, apart from the Status dropdown, which no current video shows changing.

### Step 7: Landing site (`frontend/apps/educationai-landing-astro`)

Not needed. The landing pages list exams only as a feature, with no screenshots of the Exams list or the status wording.

## Order and checks

1. Step 1, server, with its tests. Run only `backend/examinations/tests.py`.
2. Step 2, web, with its Vitest file.
3. Step 4, phone, A to G, with its Jest files. A and E go out together.
4. Steps 5 and 6, docs and guide.
5. Browser check of the web Edit modal; phone check of the new Exams tabs on a device.

The marks-count fix changes what "complete" means for exams that have departed students. After deploy, some groups may show fewer ready classes than before. That is correct, but worth knowing before announcing results.

## Open questions

1. When results are already announced, should the Status dropdown be hidden completely, or shown locked?
2. Should the phone keep the flat "All class exams" list at all? The alternative is to drop it and keep bulk delete on the group screen only.
3. Should the items in Step 4 H stay web-only? The phone could at least *share* the marks Excel template.
4. Should the wizard on the phone support schools without sections (Step 4 G)?
