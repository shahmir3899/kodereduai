# Upcoming exams count: plan

Status: **built 2026-12-17 with option A (count per class)**; not committed or deployed

## Problem

The "Examinations: N upcoming" tile on the admin/principal dashboard counts exams that are already over.

- The tile counts exams of the current year with status `SCHEDULED`. It never looks at the date.
- Passing dates do not change an exam's status. It normally stays `SCHEDULED` until its results are announced.

Live data on 2026-12-17 (read-only check):

| School | Tile shows | Really upcoming | Why |
|---|---|---|---|
| Focus Branch 1 (id 1) | 1 | 0 | 2nd Term, Class 5 (exam 120) ended 12 Dec; Mathematics marks not entered, so not announced |
| Focus Branch 2 (id 2) | 8 | 0 | 2nd Term started 4 Dec; no class announced yet |

## The rule

An exam is **upcoming** when its status is `SCHEDULED` and its start date is after today, or it has no start date yet.

- An exam that starts today is not upcoming, it has started.
- This is the rule both teacher dashboards already use (`teacherDashboardUtils.js`, `teacherDashboard.ts`).
- Tests stay out of the tile, as now (`kind=exam`).
- "Today" is the school's own date (`core.school_time.school_today`), not the phone's or browser's.

No status is changed and no data is repaired. There is no migration.

## Backend

`ExamViewSet.get_queryset` in `backend/examinations/views.py`: add `?upcoming=true`, which applies the rule above. Without it, the list behaves exactly as today.

Tests, in a small new file using the shared `seed_data`:

- past, today, future and undated exams: only the future and undated ones are returned
- a future exam that is already `PUBLISHED` is not returned
- `upcoming=true` works together with `kind=exam` and `academic_year`
- without the parameter the list is unchanged

## 1. Web app

Add `upcoming: true` next to the existing `status: 'SCHEDULED'` in the three places that share the `['upcomingExams', year]` cache. They must change together, or one would fill the cache with the old number:

- `pages/admin-dashboard/AdminDashboard.jsx:102`
- `pages/DashboardPage.jsx:174`
- `contexts/AuthContext.jsx:697` (preload)

The tile and its "upcoming" label stay as they are.

## 2. Mobile view

Not needed: the phone browser shows the same tile with the same number, and the layout does not change.

## 3. Mobile app

- `mobile/app/(admin)/dashboard.tsx:68`: the same added parameter.
- `mobile/services/examsAdmin.ts:121`: the "Upcoming" filter on the Exams screen has the same fault, because it lists every `SCHEDULED` exam. `examListParams` will also send `upcoming: true` for it, so the tile and the list agree. Finished exams that are not announced stay visible under "All".
- Add one test for `examListParams`.

## 4. Docs

- `docs/API_ENDPOINTS.md`: add `upcoming` to the exams row.
- `docs/FRONTEND_PAGES.md`: one line on what the tile counts.

## 5. User guide

Not needed: the guide text does not explain this count, no steps change, and no video has to be recorded again.

## 6. Landing site

Not needed: it mentions "upcoming school events" only in general terms.

## Checks

Run only the new and touched test files, then compare the new count with the live data (read-only). Expected: Branch 1 = 0, Branch 2 = 0.

## Release

1. Backend deploy.
2. Web upload.
3. New APK, which can wait for the next planned one.

Backend goes first. Web and phone keep sending `status=SCHEDULED` along with `upcoming=true`, so if one of them reaches an older server it shows today's number, not a wrong bigger one (an older server ignores `upcoming`). Phones with the old app keep showing the old number until they update.

## Decision (A chosen 2026-12-17)

**What should the number count?** Each class is a separate exam record, so one term exam for 8 classes shows as "8 upcoming".

- **A. Keep counting per class (recommended for this fix).** Smallest change, and it matches the phone's "Upcoming" exam filter, which lists one row per class.
- **B. Count each term exam once** ("1 upcoming"). Closer to how a principal thinks, but it needs a separate count on the server and the number will not match that filter.

## Not included

- Moving exams to another status automatically when their dates pass. It would affect marks entry, filters and announcing, so it needs its own plan.
- A "finished, results not announced" tile or reminder. It would have pointed straight at the missing Class 5 Mathematics marks, and could be a useful next step.
