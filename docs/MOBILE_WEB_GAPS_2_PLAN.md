# Phone catch-up, round 2: eight web features — plan

Status: approved 2026-12-01 with the default decisions (xlsx, 8a + 8b, teacher exports yes, teacher 403 separate).
**All four batches built 2026-12-01** (uncommitted, not tested on a phone). Ships in the next APK; 8b also needs the `assetlinks.json` file on the landing site (see Batch 4 note).

### Progress
- **Batch 1 — done 2026-12-01.** Item 1: `VoucherSheet` has "Only students who still owe money" (switch, default on,
  `withOnlyUnpaid`) and a collapsible "Voucher settings (this school)" (due day 1-28, bank account printed, note
  max 150; "Save settings" only for `canEditSettings` and only when changed; read-only note for others).
  `financeApi.updateVoucherSettings` (PUT). Logic `settingsForm/settingsChanged/validateSettings/settingsPayload/
  bankLabel` in `services/feeVouchers.ts`. Fee Collection passes `canManage`; Generate Fee Records passes true.
  Item 7: "List PDF (N records shown)" on Fee Collection for every role that sees the list; `services/feeListHtml.ts`
  (port of `feeExport.js`: header, overall + per-class summary, a page per class with breakdown, sub totals,
  signature lines, filters line, web file name) via `htmlPdf.ts`. Tests: `feeVouchers.test.ts` (+4),
  `feeListHtml.test.ts` (new, 7).
- **Batch 2 — done 2026-12-01.** Items 5 and 6: "Export PDF" / "Export Excel" on the Students list (every role that
  has the list; a teacher's list holds only their sections). Loads every student of the current class, status,
  search and parent-portal filter in pages of 200 ("Loading 200 of 640 students…"), `fetchAllStudents` stops on
  the last or an empty page. PDF: `renderStudentListHtml` (one table per class, roll order, filter line) via
  `htmlPdf.ts`. Excel: `buildStudentsSheetData` (the web's import columns) + `studentsSheetBytes`
  (`services/studentListExcel.ts`, **new dependency `xlsx@^0.18.5`**, same as the web, write only; npm audit
  flags its known read/parse issues, which the phone never uses). Item 9: "Assessment" tab on the student
  profile for admin, principal and teacher (`canAssessStudents`): month, 12 ratings, both remarks (principal
  remark read-only for teachers; the server also keeps it), Save when changed; GET/POST
  `student-term-assessment/` (`examinationsApi.getStudentTermAssessment` / `saveStudentTermAssessment`). The old
  "Earlier" tab is now a section under it. Rating chips moved to a shared `components/exams/RatingGroups.tsx`, also
  used by the class Assessments editor. Tests: `studentListExport.test.ts` (7, includes reading the .xlsx back),
  `studentAssessment.test.ts` (5).
- **Batch 3 — done 2026-12-01.** Item 4: "Put N students here" on each linked section of the Classes screen that
  has students without a section; confirm, `POST session-classes/{id}/assign-unassigned/`
  (`sessionsApi.assignUnassignedToSessionClass`, `useClassActions().assignUnassigned`, also refreshes student
  lists), toast with the server's `updated_count`. **Correction to the plan below:** the server gives every
  section of a class the same count and the web offers "Assign N here" on every linked section (the admin picks
  which), so the phone does the same, not only on the first section. Item 10: "Change" on each class teacher row
  reuses the add sheet ("Change class teacher", "Now: ..."), `PATCH class-teachers/{id}/`
  (`academicsApi.updateClassTeacher`, `useSubjectActions().updateClassTeacher`) with the add payload;
  `validateTeacherChange` asks for a different teacher not already on the section. Tests: `classesAdmin.test.ts`
  (+2), `subjectsAdmin.test.ts` (+2).
- **Batch 4 — done 2026-12-01.** 8a: `app/(auth)/reset-password.tsx` (route `/reset-password`, same path as the
  web, reads `uid` and `token`; checks the link first with `validate-token`, then New + Confirm password,
  `confirm`; expired/used link -> "Link not valid" + Send a new link; done -> Sign in). Forgot password: "Have the
  link? Paste it here" (`parseResetLink` strips spaces and line breaks that email apps add). `authApi.validateResetToken`
  / `confirmPasswordReset`. 8b: `app.json` `android.intentFilters` (https, `www.educationai.pk`, `/reset-password`,
  `autoVerify`), template `docs/android/assetlinks.json.example`. Only `www`: the apex 301s to www and Android
  does not follow redirects when verifying. Tests: `passwordReset.test.ts` (7).
  **To do by you for 8b:** fill the template with the Play app signing SHA-256 (Play Console > App integrity)
  and put it at `frontend/apps/educationai-landing-astro/public/.well-known/assetlinks.json`, then deploy the
  landing site.
  **Finding (not fixed, outside this plan):** the reset email links to `FRONTEND_URL/reset-password`, default
  `https://www.educationai.pk` (also in `backend/.env.example`). `www` is the Astro landing site, which has no
  `/reset-password` page (that page is in the main web app, `frontend/src/App.jsx`), so in a browser the link
  probably 404s today, unless Render sets `FRONTEND_URL` to a host that serves the web app. Check the Render
  value. With App Links working, phones with the app are unaffected.

Picked by you from the second web-vs-phone list (2026-12-01). Numbers below are the numbers from that list.
Found with `scripts/mobile_api_gap.py` (run into the scratchpad, not over the appendix: web 728 endpoints,
phone 597, 131 web-only) and by reading each web page and the phone screen it would go into.

| # | Feature | Web today | Phone today | Server change |
|---|---|---|---|---|
| 1 | Voucher settings (due day, bank account printed, note) | Print Vouchers window (`VoucherModal.jsx`) | Reads the due day only | None |
| 4 | Move a class's unassigned students into a section | Classes page, "Assign N here" (`ClassesGradesPage.jsx`) | Shows "N without a section", no action | None |
| 5 | Student list as PDF | Students > Export > PDF (`studentExport.js`) | No export | None |
| 6 | Student list as Excel | Students > Download Excel (`studentExcel.js`) | No export | None |
| 7 | PDF of the fee list on screen | Fee Collection > Export PDF (`feeExport.js`) | Whole-school server report and vouchers only | None |
| 8 | Reset password from the email link | `/reset-password?uid=&token=` page | The email link always opens the web | None (see 8 for the hosting file) |
| 9 | One student's monthly skills and behaviour assessment | Student profile > Assessment tab | Class-by-class Assessments screen; profile shows "Earlier" only | None |
| 10 | Change the teacher of a class teacher assignment | Subjects page > class teacher > Edit | Remove and add again | None |

No migration. Every endpoint exists and is already used by the web. Only item 8 may need a file on the web
host (see 8).

---

## 1. Web app — not needed
The web has all eight. No change.
Side finding (not fixed here, tell me if you want it): a **teacher** gets 403 on `GET voucher-settings` (the
view is an APIView, so `FinanceRoleAccessPermission` finds no teacher action). On web and phone the vouchers still
print, but the due date box starts empty instead of the school's due day.

## 2. Mobile view (phone browser) — not needed
These are web pages that already work on a phone browser (Students, Fee Collection, Classes, Subjects, Student
profile, reset page, Print Vouchers). Nothing here changes them.

## 3. Mobile app — the work

### Batch 1: fees (items 1 and 7)

**1. Voucher settings** ✅ done 2026-12-01 — `components/finance/VoucherSheet.tsx`.
- A collapsible "Voucher settings (this school)" part under the copies choice: Due day (1-28), Bank account
  printed (None + the `bank_accounts` the settings call already returns, "Name (account no.)"), Note on voucher
  (150 characters max, same placeholder as the web). "Save settings" appears only when something changed.
- `PUT /api/finance/voucher-settings/` with `due_day`, `voucher_bank_account_id` (null for None), `voucher_note`;
  on success the cached settings update, so the due date suggestion follows the new due day at once.
- Admin and principal can edit (`canManage` from Fee Collection, the new Print vouchers buttons on Generate Fee
  Records pass it too); everyone else sees the values read-only, as on the web. A note "No bank account yet. Add one
  with bank details under Finance > Accounts." when the list is empty, and the Kuickpay line when it is on
  ("The due day is used for Kuickpay bills too.").
- Also bring over the web's **"Only students who still owe money"** switch (the phone always sends
  `only_unpaid=1` today). Default on, as now.
- Pure logic in `services/feeVouchers.ts`: `settingsForm(settings)`, `settingsChanged(form, settings)`,
  `settingsPayload(form)`, `validateSettings(form)`.

**7. Fee list PDF** ✅ done 2026-12-01 — `components/finance/FeeCollectScreen.tsx`.
- Button "List PDF (what is shown)" next to the vouchers button (all roles that see Fee Collection: admin,
  principal, teacher for their sections). It covers exactly the rows on screen (`shown`: month, fee type, class,
  status, category and search filters), so a teacher only ever gets their own section.
- Same content as the web export: school name and logo, period, filters used; summary (students, classes, total
  due, collected, pending, collection rate); per-class summary table; per-class detail (roll, student, fee
  breakdown, total payable, received, balance, remarks) with sub totals; "Prepared on ...".
- Built as HTML (`services/feeListHtml.ts`, pure, tested) and turned into a PDF with the existing
  `services/htmlPdf.ts` (expo-print), shared through the share sheet like the other PDFs. File name like the
  web's: `fee-collection-<class>-<month>-<year>.pdf`.

### Batch 2: students (items 5, 6 and 9)

**5. Student list PDF** ✅ done 2026-12-01 — `components/students/StudentsListScreen.tsx`.
- An "Export" button in the list header (admin and principal; teachers too, for their own sections, since the web
  shows Export to anyone on the Students page — say if teachers should not have it).
- Loads every student of the current filter (class, status group, search), not just the pages on screen, in
  batches of 200 with a "Loading 200 of 640..." line, then builds the web's layout: school name, filter line, one
  table per class sorted by roll (Roll, Student, Parent, Parent phone, Status). HTML in
  `services/studentListHtml.ts`, PDF via `htmlPdf.ts`, share sheet. File `Students_List.pdf`.
- The web's PNG export is **not** brought over: on a phone the PDF does the same job (share to WhatsApp works
  with a PDF). Say if you want an image too.

**6. Student list Excel** ✅ done 2026-12-01 — same Export button, second choice.
- Same sheet as the web (`buildStudentsSheetData`): school and class lines, then `class_name, roll_number,
  student_name, parent_phone, parent_name`, sorted by class and roll. It stays importable by the web's
  "Upload Excel" because the columns match.
- Needs the **`xlsx` package (SheetJS) in the phone app** — plain JavaScript, no native module, the same
  version the web uses. Alternative without a new package: a CSV file (opens in Excel and Google Sheets, but
  it is not the .xlsx the web gives). **Decision 1.**
- Sheet builder in `services/studentListExcel.ts` (a port of `studentExcel.js`'s builder, tested), file
  written as base64 and shared (`shareFileBytes` already exists for zip; add 'xlsx').

**9. One student's assessment** ✅ done 2026-12-01 — `components/students/StudentProfileScreen.tsx`.
- New "Assessment" tab (admin, principal, teacher: the server's `CanManageStudentAssessments`). Month picker
  (current month first), the 12 ratings (7 skills, 5 behaviour) as 1-5 chips with "Not rated", teacher remark,
  principal remark (editable only by admin and principal, the rule already in `services/assessments.ts`),
  Save. `GET /api/examinations/student-term-assessment/?student_id=&academic_year=&month=`, then `POST` the
  same shape the web sends.
- The existing "Earlier" tab (other-branch history) moves inside this tab as a section, as on the web, so the
  tab row does not grow by two.
- Reuses `services/assessments.ts` (fields, labels, payload, principal rule) and the chip rows of the class
  Assessments screen; new pure helpers only for the single-student load/save shape.

### Batch 3: classes and subjects (items 4 and 10)

**4. Move unassigned students into a section** ✅ done 2026-12-01 — `components/academics/ClassSetupScreen.tsx`.
- On a section row that shows "N without a section" (and is linked to a master class): "Put N students here".
  Confirm "Move 12 students of Class 5 who have no section into 5 - A?", then
  `POST /api/sessions/session-classes/{id}/assign-unassigned/`; toast "Moved 12 students to 5 - A." or "No
  unassigned students found." and refresh. Admin and principal (the server's `IsSchoolAdminOrReadOnly`).
- Only on the class's first (primary) section, as on the web, so the button shows once per class.

**10. Change a class teacher** ✅ done 2026-12-01 — `components/academics/SubjectsAdminScreen.tsx`.
- Each class teacher row gets "Change", opening the existing sheet with the teacher picker prefilled; Save sends
  `PATCH /api/academics/class-teachers/{id}/` with the new teacher (the section stays the one in scope, as the
  phone screen is per section). Same duplicate check as add. Admin and principal.

### Batch 4: password reset in the app (item 8)

The email link is `https://www.educationai.pk/reset-password?uid=…&token=…` (`FRONTEND_URL`). Two parts:

- **8a. Reset screen in the app** ✅ done 2026-12-01 — new route `app/(auth)/reset-password.tsx`: reads `uid` and `token`,
  checks them (`POST /api/auth/password-reset/validate-token/`), then New password + Confirm with the phone's
  existing password rules (`services/password.ts`), `POST /api/auth/password-reset/confirm/`, then "Password
  changed" and Sign in. An expired or used link says so and offers "Send a new link" (the existing
  forgot-password screen). The forgot-password screen also gets "Have the link? Paste it here", which reads
  `uid` and `token` from a pasted link, so it works even when the link opens in the browser.
- **8b. Open the email link in the app (Android App Links)** ✅ built 2026-12-01 (needs the hosting file) — an `intentFilters` entry in `app.json` for
  `https://www.educationai.pk/reset-password` (and `educationai.com.pk`) with `autoVerify`, plus the file
  `/.well-known/assetlinks.json` on the web host with the app's package name and the Play signing certificate
  SHA-256. Without that file Android 12+ opens the link in the browser, not the app. It is a native change, so
  it needs the new APK (this work ships in one anyway) and the file must be put on hostnext by you.
  **Decision 2**: build 8a only, or 8a + 8b.

### Tests (jest, `mobile/__tests__/`)
- `feeVouchers.test.ts` (extend): settings form/changed/payload/validation, only-unpaid switch params.
- `feeListHtml.test.ts`: totals, per-class summary, sub totals, filters line, escaping, file name.
- `studentListHtml.test.ts` and `studentListExcel.test.ts`: grouping and roll order, header rows match the web's
  import columns, batch loading stops at the end.
- `studentAssessment.test.ts` (new): single-student load/save shape, principal remark rule.
- `classesAdmin.test.ts` (extend): when the "Put N here" button shows (primary section, linked, N > 0), texts.
- `subjectsAdmin.test.ts` (extend): change-teacher payload and duplicate check.
- `passwordReset.test.ts`: link parsing (full link, pasted with spaces, missing token), validation messages.
- While building: only these files; full mobile suite once at the end.

### Build order
Batch 1 (fees) → Batch 2 (students) → Batch 3 (classes) → Batch 4 (reset). Stop after each batch for your
review, as with the fee generation work. No commits unless you ask.

## 4. Docs
- ✅ `docs/MOBILE.md`: one bullet per batch (what was added, files, the xlsx package if chosen, the App Links setup
  and the assetlinks.json file if 8b is chosen).
- This plan file: mark each item done as it lands.
- `docs/MOBILE_API_GAP_APPENDIX.md`: re-run `scripts/mobile_api_gap.py` at the end so the appendix shows the
  smaller gap.
- CLAUDE.md: no convention change — not needed.

## 5. User guide — not needed
The native app has no in-app guide; `userGuide.json` describes the web, which does not change. The "phone"
guide videos record the web in a phone browser, so none go stale. No videos.

## 6. Landing site — not needed
No landing page describes these phone screens. `FeePayments.astro` talks about vouchers in general terms
that stay true.

---

## Decisions needed (defaults in brackets)
1. Student Excel on the phone: add the `xlsx` package (same file as the web) or CSV only? [xlsx]
2. Password reset: in-app reset screen only (8a), or also open the email link in the app (8a + 8b, needs
   `assetlinks.json` on the web host and the signing SHA-256)? [8a + 8b]
3. Student list export for teachers (their own sections), as on the web? [yes]
4. Fix the teacher 403 on voucher settings (server: allow teachers to read it) as part of this? [no, separate]

## Release
Phone-only (plus the hosting file if 8b) → ships in the next APK. No backend deploy needed.
Sizes: Batch 1 about one session, Batch 2 one to two, Batch 3 half, Batch 4 one.
Not verified on a device until the phone test.
