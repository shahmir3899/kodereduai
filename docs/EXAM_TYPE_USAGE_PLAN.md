# Exam type usage: plan

Status: **built 2026-12-15, uncommitted.** Tests: server 9 new, web 4, phone 4. Browser-checked on the scratch servers:
web at desktop and 375 px, phone app as admin and manager. Not yet on a real phone.

Built differently from the plan: on the phone the exam list opens inside the Edit sheet, because stacking two sheets is
unreliable on iOS and closing the form would lose unsaved edits. Roles that may not see usage get the plain type list
(no `usage`) rather than an error, so their exam pickers keep working; the exams list answers 403. The counts are
refreshed by reloading them whenever the page opens.

## Goal

The Exam Types page shows only a name, a weight and a "Final" badge. Show which types are in use, stop offering a
delete that cannot work, and warn before an edit that changes existing report cards.

## What happens today

| Action | Today | Problem |
|---|---|---|
| Look at a type | Name, weight, Final | Used, unused and duplicate types look the same |
| Delete a used type | Server refuses (409, "... has 14 exams, so it can't be deleted. Rename it instead.") | The user finds out only after confirming |
| Delete an unused type | Deleted | Question bank questions with this type lose the label, with no notice (`SET_NULL`) |
| Change the weight | Saved, no notice | Report cards with Weighted Average on read the weight live, past years included |
| Change "Final" | Saved, no notice | The promotion status appears on or disappears from report cards whose main exam has this type |
| Rename | Saved, no notice | The new name shows on every exam of this type |

## Counting rules

- **One exam = one row on the Exams page.** An exam group counts once however many classes it has; a test or single
  class exam without a group counts once.
- **In use** = at least one class exam of the type is active. The years and the latest date come from these.
- **Removed** = every class exam of it is removed (`is_active=False`). Counted separately, since it still blocks delete.
- A group with no class exams left is also counted as removed: `ExamGroup.exam_type` is RESTRICT as well.
- **Can be deleted** = no exam and no group of any kind has the type. This is the same rule the database enforces.
- Counts are for the whole school and all years, not the year picked at the top.

## Wording

| State | Usage line | Delete |
|---|---|---|
| In use | Used by 14 exams in 2 years · latest Oct 2026 | "In use, can't be deleted" |
| In use, some removed | Used by 14 exams in 2 years · latest Oct 2026 · 2 removed | "In use, can't be deleted" |
| Only removed ones | Only used by 2 removed exams | "Used by removed exams, can't be deleted" |
| Not used | Not used yet | Delete button |

"Latest" is the newest end date (or start date), which may be in the future. It is left out when no exam has dates.

**Edit warnings** (inside the edit form, only for a type in use, only once that field differs from the saved value):

- Weight: "14 exams use this type. Report cards that use Weighted Average will change, including past years."
- Final turned on: "Report cards whose main exam is this type will show the promotion status."
- Final turned off: "Report cards whose main exam is this type will stop showing the promotion status."
- Name: "The new name will show on all 14 exams."

These warn; they do not block saving. **Delete confirm** for an unused type that questions carry: "12 questions in the
question bank will lose this label."

## Server

`backend/examinations/views.py` and `serializers.py`. No migration.

1. `GET /api/examinations/exam-types/?with_usage=true` adds a `usage` object to each type:
   `{exam_count, year_count, latest_date, removed_count, question_count, can_delete}`.
   Opt-in, because the pickers (wizard, bulk tests, marks entry, exam edit) also load this list and do not need it.
2. Work the counts out with a fixed number of grouped queries for the whole list, not one query per type.
3. New `GET /api/examinations/exam-types/{id}/exams/`: the exams of a type, newest year first. Each row:
   `{name, academic_year_name, start_date, end_date, class_count, is_group, removed}`. Same school scoping and module
   check as the list.
4. Access: the usage figures and this list are refused to teachers, whose exam list is limited to their own classes.
   They have no Exam Types page.
5. The delete check itself is unchanged and stays the safety net.

**Tests** (new file `backend/examinations/test_exam_type_usage.py`, shared `seed_data` school):
a three-class group counts once; removed exams and empty groups are separate and block delete; `can_delete` agrees with
what DELETE really answers; another school's exams are never counted; no `usage` without the flag; the query count does
not grow with the number of types; a teacher is refused.

## 1. Web app

`frontend/src/pages/examinations/ExamTypesPage.jsx`, `frontend/src/services/api.js`

- Load with `with_usage`, under its own query key below `['examTypes']`, so the pickers' cached list is not replaced
  and existing refreshes still reach it.
- Usage line on each card. When the type has any exam it is a button that opens a list of them, grouped by year.
- Delete replaced by grey text when `can_delete` is false. Edit warnings and delete confirm as above.
- Creating or deleting an exam also refreshes the counts.
- If the server does not send `usage` yet, the page behaves as today.

## 2. Mobile view

Same page on a phone browser. The cards are already one per row; the usage line wraps under the weight. The exam list
opens in the shared `Modal` and scrolls inside it. Check at 375 px. No card-system change.

## 3. Mobile app

`mobile/components/exams/ExamTypesScreen.tsx`, `hooks/useExamSetup.ts`, `services/examSetup.ts`, `services/api.ts`

- Usage line under the weight. Tapping a row still opens Edit for admin and principal; "See the exams" is a button
  inside that sheet. Managers cannot edit, so for them a tap opens the exam list.
- Delete button in the sheet replaced by the grey text when the type is used. Same edit warnings and delete confirm.
- Wording lives in small helpers in `services/examSetup.ts`, with Jest tests.
- An old server sends no `usage`: the screen then looks as it does today.

## 4. Docs

`API_ENDPOINTS.md` (the flag and new endpoint), `API_RESPONSES.md` (sample), `FRONTEND_PAGES.md`, `MOBILE.md`.
`CLAUDE.md`: not needed, no convention changes.

## 5. User guide

`frontend/src/data/userGuide.json`, "Step 2: Create Exam Types": one added step on the usage line and why a used type
cannot be deleted. Guide video: not re-recorded; adding a type works the same way. The usage line will be missing from
the old video, which is acceptable.

## 6. Landing site

Not needed: a small clarity fix on a settings page, and the site does not mention exam types.

## Order of work

1. Server and its tests.
2. Web page, then a browser check at desktop and 375 px on the scratch servers.
3. Phone screen and Jest tests, then a check in Expo web.
4. Docs and guide text.

Release: backend first, then web and the app. It can go with the uncommitted exams parity work.

## Left out on purpose

- **Merging two types.** It moves real exams; build it only if schools turn out to have duplicates.
- **Locking the weight of a used type.** Schools must be able to correct a mistake; the warning is enough.
- **Freezing old report cards at the old weight.** A real fix for past years, but a much larger change that needs its
  own decision.
- **Links from the exam list to each exam.** Can be added later; the list answers "where is this used".
