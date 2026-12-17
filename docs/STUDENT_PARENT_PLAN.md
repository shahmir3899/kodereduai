# Students and parents: one plan

Status: **approved 2026-12-17**, with the three decisions below. See Progress at the bottom for what is built.

The work is split into 6 sessions. Each one starts fresh, reads only this file and the files its section names, and ends by updating "Progress" at the bottom.

## Aim

Families see one correct figure everywhere, can follow and hand in homework, and land on the right page from a notification. Admins can set up a whole class of parents at once, with AI helping on the unclear cases.

## Decided with the user (2026-12-17)

- Fix all six faults found in the review.
- Attendance and exam percentages each get one rule, kept on the server.
- **Only admins and principals link children to parents.** A parent never adds a child, so there is no "enter another code" screen.
- Suggestion 1 (different temporary passwords, forced change, login slips) is **skipped**. Bulk student logins keep one shared password, so the risk of classmates using each other's accounts stays.
- Suggestions 2 to 10 are in.
- Tests are written and run once, in Session 6. The one exception is the bus tracking fix (see Decisions).

## Answer: "which photo are we taking?"

A photo of the **student's homework**, such as a notebook page. Today a student can only type text or paste a link. They will be able to take or choose up to 5 photos, or attach one PDF. It is not a photo of the student.

---

## Session 1: Correct figures and the privacy fix

| # | Fix | How |
|---|---|---|
| 1 | Wrong fee balance | The phone stops adding months together. "Outstanding" comes from `finance/student_balance.py::student_fee_summary`, the figure staff already see. It always means what is owed today, whichever year is chosen. For the chosen year, "Charged" leaves out balances carried in from earlier months. |
| 2 | Bus tracking open to everyone | `route-journey/track/<student_id>/` allows only the child's linked parent, the student, and the admin or principal of that school. Everyone else gets 403. The old `journey/track`, `journey/history` and `journey/update` addresses get the same check, and `route-journey/history` is limited to admins and drivers of the school. |
| 3 | Late counted as absent | New `attendance/rates.py` holds the one rule: present, late and leave count as attended. The parent and student portals, the overview, the profile and the risk report all call it. The phone's own calculation is deleted. |
| 4 | Two exam percentages | One rule: **total marks obtained / total maximum**, leaving out absent and unmarked subjects. The report card already works this way. One server function feeds the child card, Results, both Homes and the web. |
| 5 | Pull to refresh | Parent Home also reloads every child's figures. Student Home also reloads results, the day's status and notifications. |
| 6 | Class holidays missing for parents | The parent calendar sends `student_id`, which the server already accepts. |

**Old apps keep working.** The fee and attendance addresses return plain lists today. The totals are added only when the app asks with `?with_summary=1`.

**Visible change:** some "Last exam" figures for parents will move by a few points, because the rule changes. Risk and promotion reports keep their own exam scoring for now; changing them would change decisions about students.

Files: `backend/finance/student_balance.py`, `backend/students/history.py`, `backend/students/views.py`, `backend/parents/overview.py`, `backend/parents/views.py`, `backend/transport/views.py`, `mobile/services/{studentPortal,parentPortal}.ts`, `mobile/hooks/{useParent,useStudentPortal}.ts`, both Home screens, `frontend/src/utils/portalFees.js`.

No database change.

## Session 2: Homework, notifications, payment and profile

**Homework for parents**
- New address `children/<id>/assignments/`, sharing one function with the student's list.
- New "Homework" page for each child: To do, Handed in and Marked, with the teacher's feedback. Read only; only the student hands in work.
- Parent Home shows "2 tasks due, 1 overdue" in the attention strip.

**Handing in photos**
- Up to 5 photos or one PDF, made smaller on the phone before sending, stored through `core.storage`.
- A student can replace the work until the due date or until it is marked, whichever comes first.
- Teachers see the pictures in their submissions list on web and phone.
- **Database change:** one new `attachments` field on `AssignmentSubmission`.

**Notifications open the right page**
- The server sends the type and the student with each push. The saved notification already holds both.
- Absence opens attendance, fee opens fees, result opens results, date sheet opens the exam schedule, homework opens the task, leave decision opens Leave.
- The same works from the inbox list and from Home. Anything unknown opens the inbox, as now.
- New notification when homework is published. It is sent at the moment of publishing, because production has no background worker.

**All voucher payment options on the Fees page**
- A "Ways to pay" block for parent and student with everything the school prints on its voucher: Kuickpay, up to 2 bank or wallet accounts with Copy buttons, the QR picture, the WhatsApp screenshot line with a button that opens WhatsApp, and the office line.
- Read from the same settings as the voucher (`finance/vouchers.py::voucher_accounts`), so there is nothing new to set up.
- The office line shows again when nothing else is set. Today it never appears.

**Profile**
- Uploading a photo, name, phone and email already works (tap the picture in the header), but it is hard to find, and the student has two different pages called "My Profile".
- They become one page: photo at the top, then account details, then the school record (read only), then Change password, notification choices and app lock.
- The student's school photo stays the school's. A student's own upload changes only their account picture.

**Small fix:** "Apply leave" on a child's card opens the form with that child chosen.

Files: `backend/lms/models.py`, `backend/students/views.py`, `backend/parents/{views,urls}.py`, `backend/notifications/{engine,triggers,tasks}.py`, `mobile/services/notificationRoute.ts`, `mobile/components/student/*`, `mobile/components/parent/*`, `mobile/components/profile/ProfileScreen.tsx`, `frontend/src/pages/{parent,student}/`.

## Session 3: Setting up parents in bulk

**Bulk invites (suggestion 2)**
- Pick a class or tick students, then "Invite parents". A preview sorts them into four groups: will be invited, already linked, invite still open, and phone number missing.
- Families with several children here get **one** invite for all of them.
- Printable slips, several per page: child names, code, QR and three steps in English and Urdu. Each family also has a Share button.
- Runs in batches with a progress bar, like fee generation.

**One parent, one login (suggestion 3)**
- The admin decides which children an invite covers. Likely siblings are offered as ticks.
- If the phone number already belongs to a parent in this school, the admin sees "This parent has a login: link instead", and no new code is made.
- Registering with a phone number that already has a parent login here is refused, with "Ask the school to link this child to your account".
- For duplicates that already exist, an admin can merge two parent logins after a preview.

**Stronger checks (suggestion 4)**
- An invite needs a phone number, and the number typed at registration must match it. Formats such as 0300 and +92 300 count as the same.
- Codes get an attempt limit, and a used code cannot be used twice at the same moment.
- Invite, revoke, link, unlink, primary change and merge are all written to the audit log.
- Only one primary contact per child. Staff call and share buttons use that parent. Notifications still go to every linked parent, and the wrong text "gets the school's messages first" is corrected.

**Account setup dashboard (suggestion 6)**
- For each class: students and parents with a login, with an open invite, with nothing, and never signed in.
- Tap a number to see the names, then invite or remind them all. People without the app are reminded through the phone's share sheet.

**Database change:** `ParentInvite` covers several students, and counts attempts and times shared.

Files: `backend/parents/{models,serializers,views,urls}.py`, new `backend/parents/invites.py`, `mobile/components/students/{ParentLinksSheet,BulkStudentSheets}.tsx`, `mobile/app/(auth)/register.tsx`, `frontend/src/pages/students/parents/`.

## Session 4: Family record and admission

**Family record (suggestion 5)**
- Extends the existing `SiblingGroup` in Finance, which already groups brothers and sisters. No second family system is built.
- Adds guardians to the group: name, relation, phone, email, primary, and the parent login if there is one.
- One family page: children, guardians, logins and the total owed by the family.
- The parent and guardian boxes on each student stay in place and are kept in step. Removing them is a separate decision for later.
- Existing students are grouped only after an admin confirms a preview. Nothing is merged silently.

**Admission (suggestion 7)**
- When an enquiry becomes a student, the app looks for siblings already in the school, offers to join that family, and prepares the parent invite. The admin confirms all of it on one screen.

**Database change:** new guardian table linked to `SiblingGroup`. This is the largest one; the exact fields are shown for approval at the start of the session.

Files: `backend/finance/{models,sibling_detection,sibling_confirmation}.py`, `backend/admissions/views.py`, matching web and phone screens.

## Session 5: AI

Rule for all of it: AI suggests, a person approves, and nothing is saved before that.

- **Family matching (suggestion 8):** fixed rules find the sure matches first, at no AI cost. AI looks only at unclear pairs ("Mohd" and "Muhammad", Urdu and English spellings) and gives a reason. Only names are sent; phone numbers are compared on our server.
- **Data clean-up (suggestion 9):** fixed rules find missing or badly written phone numbers, duplicates and repeated guardians. Guardian ID card photos go through the existing document scan (`core/document_scan.py`) to fill name and relation. An ID card carries no phone number, so that still comes from the family.
- **Aura for admins (suggestion 10):** "Which Class 5 parents have no login?" and "Invite them", with an approval card. It uses the Session 3 invite code, not a second copy.
- **Aura for parents:** "This week" on parent Home: attendance, homework, results and fees for each child in a few lines, English or Urdu. The numbers come from the server and AI only words them. It is made when the parent opens the app and kept for the week, because production has no scheduler.

Before starting: the AI provider privacy settings are still unset. They decide which provider may see children's names.

Files: `backend/assistant/skills/{parent_tools,student_tools}.py`, `backend/finance/sibling_detection.py`, `backend/core/document_scan.py`.

## Session 6: Tests, docs and release

1. Write the tests for Sessions 1 to 5: fee totals with carried balances, the two percentage rules, every "another family's child" refusal, invite checks, and notification pages.
2. Run the full server, web and phone tests once, then fix what fails.
3. Browser check on School 37 for admin, parent and student. No real families.
4. Update docs, guide steps and landing site.
5. Prepare the release list.

---

## The six surfaces

### 1. Web app
Same fixes and features: exam rule, Homework page for parents, photo hand-in, Ways to pay, invites, setup dashboard, family page. Bulk printing is mainly for the web.

### 2. Mobile view
New lists use the `src/components/cards/` system. Invite preview and dashboard become cards on a phone browser.

### 3. Mobile app
Everything above except printing a whole class of slips; the phone shares the PDF instead. No new native package is expected, so one APK at the end.

### 4. Docs
`API_ENDPOINTS.md`, `API_RESPONSES.md`, `BACKEND_APPS.md`, `FRONTEND_PAGES.md`, `MOBILE.md`, `MOBILE_QA.md`.

### 5. User guide
New steps: inviting a class of parents, homework for parents, handing in photos, ways to pay. Text only; videos only if you ask.

### 6. Landing site
Parent app feature list: homework, ways to pay, easy parent setup, weekly summary. New screenshots from Demo School 42.

---

## When to start a new session

Start a new one after **every** session above. Each covers a different part of the code, and a long history costs more on every step. This review session should end once the plan is approved.

Order: 1, 2, 3, 4, 5, 6. Session 2 does not depend on 3 to 5. Session 4 needs 3. Session 5 needs 3 and 4.

First message for each:

> Read docs/STUDENT_PARENT_PLAN.md. Do Session N only. No tests until Session 6 (Session 1: test the bus tracking fix only). Show me database changes before making them. Update Progress at the end.

To keep tokens low: read only the named files, search before opening a file, no full test runs, no videos, no browser checks before Session 6.

## Release order

1. Database changes on Supabase, each after your approval and a backup.
2. Backend.
3. Web upload.
4. One APK.

## Risks

- **Tests at the end.** A mistake in Session 1 may only show in Session 6. The old fault also stays live until release, which matters most for bus tracking.
- **Phone match.** Families whose number on record is old cannot register until staff correct it. The setup dashboard lists them.
- **Family merge.** Joining two wrong families would show one family's children to another, so every merge needs a person to confirm it.
- **Storage.** Homework photos add up. Size and count are limited.

## Decisions (approved 2026-12-17)

1. **Bus tracking goes out early.** At the end of Session 1, test only that fix, so the user can release it alone. Keep it in its own commit-sized change.
2. **Exam rule:** total marks obtained / total maximum, as on the report card.
3. **Parents do not hand in homework** for now; they can only view it.

Database changes still need their own approval when each session reaches them.

## Progress

- Session 1: **built 2026-12-17, uncommitted.** No database change. The bus tracking tests pass. The phone type check passes. Nothing else has been run; that is Session 6.
  - Bus tracking can be released alone: `backend/transport/views.py` and `backend/tests/test_transport_tracking_privacy.py`. Nothing else in Session 1 needs it, and it needs nothing else.
  - Added on the user's request: `route-journey/update/` (the bus position) now accepts only the trip's driver, the driver of that route's vehicle, and the school's admin or principal.
  - The rules live in: `finance/student_balance.py::family_fee_totals` (built on `student_fee_summary`), `attendance/rates.py`, `examinations/exam_percentage.py`. The overall grade now uses the same exam percentage.
  - `?with_summary=1` on both fee addresses and the parent attendance address returns `{records, summary}`. Without it they still return the plain list.
  - Release the backend before the web and the app: both now read `summary` and the exam's `percentage`.
  - For Session 6: tests for the three rules and `?with_summary=1`. Web and phone tests that described the old answers were edited but not run.
  - Seen, not changed:
    - `route-journey/end/` lets an admin of one school end another school's journey.
    - `journey/start/` and `journey/end/` look up `Student.user`, which does not exist, so they fail. The phone does not call them.
    - The printable student report counts leave as missed, and so does Aura's class attendance figure. `session_health_service.py` leaves out late.
    - The staff student profile still shows an "Average" of subject percentages for each exam.
    - Aura's `get_child_fees` reads the plain fee list, so it can add months together. Look at this in Session 5.
- Session 2: not started
- Session 3: not started
- Session 4: not started
- Session 5: not started
- Session 6: not started
