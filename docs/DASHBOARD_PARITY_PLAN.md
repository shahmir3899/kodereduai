# Admin, principal and finance dashboards: web and phone in step — plan

Status: approved 2026-12-01 with the default decisions (quick actions by role, Reports -> finance, scratch principal).
**All four items built 2026-12-01** (uncommitted). Web ships with the next frontend deploy, phone with the next APK.

### Progress
- **Item 2 — done.** `FinanceDashboardPage.jsx`: PDF button for `isSchoolAdmin || isPrincipal`. Test
  `FinanceDashboardExport.test.jsx` +1 (principal). Browser: principal clicked PDF, `generate-instant` answered 200.
- **Item 1 — done.** `DashboardRouter`: PRINCIPAL -> `AdminDashboard`. New `components/dashboard/moduleCards.js`
  (`buildModuleCards`, `buildQuickActions`), used by AdminDashboard and DashboardPage. AdminDashboard adds the
  Module Overview (top of the left column; extra queries `upcomingExams`, `transportDashboard`, `hostelDashboard`
  with DashboardPage's keys) and `AIInsightsWidget` (Predictors) under Session health. Quick actions: "Record
  Payment" -> `/finance/fees/collect`, "Reports" renamed "Finance Reports" -> `/finance` (finance module only), on
  both pages. DashboardPage's own default-role quick actions now use the same helper (its old non-principal list
  had "Mark Attendance"; the shared admin list has "New Enquiry" instead). Test `moduleCards.test.jsx` (7: lists,
  every href is a real App.jsx route, module gating, card figures, router sends both roles to AdminDashboard).
  Browser on the scratch servers (backend 8300 SQLite, web 3400; confirmed by a Supabase-only subdomain 404ing):
  principal and school admin each see the attention strip, module overview (9 cards), Predictors, their own quick
  actions; no failed API calls; "Record Payment" opens Collect Payments; 375 px has no sideways scroll.
- Docs: `FRONTEND_PAGES.md`, `FRONTEND_COMPONENTS.md` updated.
- **Item 3 — done.** `homeQuickActions` in `services/adminDashboard.ts` (14 tiles at most: adds Lesson Plans
  -> `/(admin)/lesson-plans`, Exams -> `/(admin)/exams-manage`, Classes -> `/(admin)/classes`, Reports ->
  `/(admin)/finance/reports`, each module-gated; an action whose route does not resolve is dropped). Test
  `adminDashboard.test.ts` +2.
- **Item 4 — done.** `components/dashboard/CalendarCard.tsx` + `services/calendarCard.ts`, after the attendance
  block, academics module only. Month view and exam groups (query root `calendarMonth`, which the calendar's edits
  refresh), Monday-first strip with dots, tap a day for its rows, "Coming up" (next 5 from today across this and
  next month; plain Sundays left out; exams from today if running), Full calendar. Test `calendarCard.test.ts` (8).
- Metro web check (scratch backend 8300, principal, 375 px): card shows December with Sundays marked, tapping
  Sun 6 lists "Sunday · Off day", "Coming up" empty state, Full calendar -> `/calendar`, Reports ->
  `/finance/reports`, 14 quick-action tiles, no console errors. The scratch school has no events or exam groups
  this month, so entry and exam rows were checked by the unit tests only.

From the 2026-12-01 comparison of the admin/principal home and the finance dashboard on web and phone.
You picked all four points. Correction to that comparison: the web principal's quick actions are Lesson plans,
Examinations, Classes, Staff directory, Send notification, School setup, Reports. "Add student", "Record payment" and
"Mark attendance" are not among them.

Found while checking (now part of item 1): two web quick actions go nowhere. **"Record Payment"** links to
`/finance/fee-payments` and **"Reports"** links to `/reports`. Neither route exists in `App.jsx`, so both
fall through to the catch-all and bounce back to the home page. They are on both web homes.

| # | Item | Where the work is | Server change |
|---|---|---|---|
| 1 | One web home for school admin and principal (plus the two dead links) | Web | None |
| 2 | Finance dashboard PDF button for principals | Web | None (the server already allows it: `CanGenerateInstantReport` lets `ADMIN_ROLES` in, and PRINCIPAL is an admin role) |
| 3 | Phone home quick actions: Reports, Lesson plans, Exams, Classes | Phone | None |
| 4 | Academic calendar on the phone home | Phone | None (same calls as the web widget) |

No migration, no new package, no native module (no APK rebuild needed for the phone part beyond the normal next APK).

---

## 1. Web app

### Item 1: one home for school admin and principal
Today `DashboardRouter.jsx` sends SCHOOL_ADMIN to `admin-dashboard/AdminDashboard.jsx` and PRINCIPAL to the older
`DashboardPage.jsx variant="principal"`. The phone already gives both roles one home with everything, so the web
follows the phone.

- `DashboardRouter`: `case 'PRINCIPAL': return <AdminDashboard />`. `DashboardPage` stays for the `default` case
  (super admin with no school role and any role not listed), untouched.
- `AdminDashboard` gains the two parts only the principal had:
  - **Module overview** (the `ModuleHealthCard` grid: attendance, finance, HR, exams, admissions, transport,
    library, hostel, inventory). The card-building code moves out of `DashboardPage` into a shared helper
    (`components/dashboard/moduleCards.js`), so both pages use one copy. It uses the queries `AdminDashboard`
    already makes, plus the upcoming-exams, transport and hostel counts `DashboardPage` fetches (same query keys,
    so they share the cache).
  - **Students at risk / predictors** (`AIInsightsWidget`): shown to both roles.
- What the principal gains by moving: the "Needs attention" strip, the day stepper on student attendance, the
  "Today at a glance" card, the date and OFF-day badge in the header.
- Academic insights: folded and loaded on open, for both roles (the principal's page loads it straight away today;
  it is the heaviest call on the page).
- Academic calendar and guide progress: already on both pages, no change.
- **Quick actions by role**, one list:
  - Both: Staff directory, Send notification, School setup, Reports (see the fix below).
  - School admin: Record payment, Add student, New enquiry.
  - Principal: Lesson plans, Examinations, Classes (as today).
  - **Decision 1**: keep these role lists, or give both roles the same full list. [keep by role]
- **Dead links fixed**: "Record Payment" → `/finance/fees/collect` (the Collect Payments page, the same target the
  phone's "Collect fee" uses). "Reports" → **Decision 2**: point it at `/finance` (the Finance dashboard, which has
  the PDF export, since `/finance/reports` already redirects there), or remove the tile. [point it at /finance]
- Tests (vitest): new `pages/admin-dashboard/__tests__/AdminDashboard.test.jsx`: a principal gets the module
  overview, predictors and attention strip, and their own quick actions; a school admin gets theirs; no quick
  action links to a route that does not exist (checked against the route list); Record payment goes to
  `/finance/fees/collect`. `DashboardRouter` sends PRINCIPAL to AdminDashboard.

### Item 2: finance PDF for principals
- `FinanceDashboardPage.jsx` line ~205: `{isSchoolAdmin && <button …PDF…>}` becomes `{(isSchoolAdmin || isPrincipal) && …}`.
  The comment above it says the server's instant reports are "admin and principal only"; the button just did not
  follow. A finance manager (MANAGER with `can_manage_finance`) still gets no button (the server refuses them).
- Test: `pages/__tests__/FinanceDashboardExport.test.jsx` gains a principal case (button shown and posts the same
  request); the finance-manager case stays (no button).

## 2. Mobile view (phone browser)
- Item 1 changes what a principal sees on the web on a phone: `AdminDashboard` already stacks to one column on a
  narrow screen (it is the school admin's page today), and the module overview grid is `grid-cols-2 sm:grid-cols-3`,
  so it fits. Check at 375 px in the browser after building: attention strip, module overview, quick actions.
- Item 2: the PDF button sits in the header actions, which already wrap on a phone. No other layout work.

## 3. Mobile app

### Item 3: quick actions on the phone home ✅ done 2026-12-01
`app/(admin)/dashboard.tsx`, the `quick` list. Added, each behind the same module check as the web:
- **Lesson plans** (`academics` module) → `/(admin)/lesson-plans`
- **Exams** (`examinations`) → `/(admin)/exams-manage`
- **Classes** → `/(admin)/classes`
- **Reports** → follows Decision 2: the Financial Reports screen `/(admin)/finance/reports` (finance module) when
  the web points at the finance dashboard; left out if the web tile is removed.
The phone keeps one list for admin and principal (it does today); with Decision 1 "keep by role", the phone shows
the principal's three academic tiles to both roles, because the phone has no role split on Home and the tiles are
only shortcuts to screens both roles can open. 13 tiles at most; `TileGrid` already wraps.
Route lookups go through `routeFor('admin', …)` like the others, so a route that does not exist fails a test.
Test: `__tests__/adminDashboard.test.ts` (extend, or a small pure `quickActions(isModuleEnabled)` helper moved
into `services/adminDashboard.ts` and tested there): which tiles show per module, every route resolves.

### Item 4: academic calendar on the phone home ✅ done 2026-12-01
New `components/dashboard/CalendarCard.tsx`, placed after the attendance block and before "Needs attention"
(where the web puts it, under the key figures).
- Same data as the web widget: `sessionsApi.getCalendarMonthView({ academic_year, year, month })` and
  `examinationsApi.getExamGroups({ academic_year, page_size: 100, is_active: true })`, same query keys as the
  phone's Calendar screen so they share the cache.
- Phone layout (a month grid with hover popovers does not suit a phone): a header "Academic calendar" with
  ‹ month › steppers and "Full calendar" (→ `/(admin)/calendar`), then a small month strip with a coloured dot per
  day that has something (OFF day red, event its colour, exam indigo, as the web), and under it **"Coming up"**: the
  next 5 entries from today in this and next month (date, name, OFF day / event / exam). Tapping a dotted day lists
  that day's entries under the strip.
- Read-only, like the web widget (editing stays on the Calendar screen). Hidden when there is no academic year.
  Shows "Nothing on the calendar this month." when empty; a failed load shows the usual retry line.
- Pure logic in `services/calendarCard.ts` (merge month entries and exams, dots per day, next N from today,
  month stepping across the year boundary), tested in `__tests__/calendarCard.test.ts`, mirroring the web widget's
  tests (month steps, year rollover, one row per entry).

## 4. Docs
- `docs/FRONTEND_PAGES.md`: the dashboard route now uses `AdminDashboard` for SCHOOL_ADMIN and PRINCIPAL.
- `docs/FRONTEND_COMPONENTS.md`: shared `moduleCards` helper; `DashboardPage` now only for the default case.
- ✅ `docs/MOBILE.md`: Home gets the calendar card and the four quick actions.
- This plan file: mark each item done as it lands. CLAUDE.md: no convention change, not needed.

## 5. User guide — not needed
- Checked the guide text: 7.2 Finance Dashboard already says "click 'PDF' to download a finance report", and 20.1 AI
  Dashboard Insights already says "The dashboard lists what needs attention". Today both are untrue for a principal
  on the web; after items 1 and 2 they are true for every admin role. No section describes the home's quick actions
  or calendar step by step. So no text change.
- Guide videos: 7.2 and 20.1 have no video, so nothing goes stale. No videos.

## 6. Landing site — not needed
`public/screens/dashboard-desktop.webp` and `dashboard-mobile.webp` show the school admin's home, which does not
change apart from the Record payment / Reports links (not readable in a screenshot). No copy describes the principal
home or the finance PDF button.

---

## Build order
1. Item 2 (one line + test), then item 1 (web), checked in the browser as `focus3899` (school admin) and a principal
   account on the local servers.
2. Items 3 and 4 (phone), then the touched phone tests and a Metro web check of Home.
3. Docs and guide, then the web and mobile test files touched; full suites only at the end.
Stop after the web part (1-2) for your review, then the phone part. No commits unless you ask.

## Decisions needed (defaults in brackets)
1. Quick actions on the web: keep the admin and principal lists different, or one full list for both? [keep by role]
2. The dead "Reports" tile: point it at the Finance dashboard (web) and Financial Reports (phone), or remove it on
   both? [point it at finance]
3. A principal test account for the browser check: is there one on the local seed, or should I make one on the
   scratch server only (SQLite, never Supabase)? [scratch server only]

## Release
Web: the main frontend deploy (hostnext). Phone: the next APK. No backend deploy.
