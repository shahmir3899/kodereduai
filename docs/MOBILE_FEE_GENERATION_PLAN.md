# Mobile fee generation: catch up with the web — plan

Status: **plan, awaiting approval** (2026-11-30). Nothing built yet.

The phone's Generate Fee Records screen (`mobile/components/finance/FeeGenerationScreen.tsx`) lags the web
(`frontend/src/pages/fee-collection/FeeGenerationSurface.jsx`, `CreateSingleFeeModal` in `FeeModals.jsx`).
Eight gaps, numbered as found:

| # | Gap | Fix in step |
|---|-----|-------------|
| 1 | Student found only by school-wide search (first 6 hits) | B1 |
| 2 | No "record already exists" warning before Generate | B2 |
| 3 | Generating is a separate menu screen; nothing on Fee Collection | C1, C2 |
| 4 | Structure amount shown as a text line, not a field | B3 |
| 5 | Class/school run is one big request (can time out, no progress) | A1, A2 |
| 6 | No Kuickpay numbers after generating; no "Issue missing numbers" | A1, A3 |
| 7 | Thin preview (no skipped warning, no optional-fee enrolment, no student list) | A4 |
| 8 | Nothing after it finishes (no summary, no month jump, no vouchers) | A5 |

No server change: every endpoint already exists (`generate_monthly` with `batch_offset`,
`issue_kuickpay_bills`, `generation_preview`, `resolve_fee_amount`, `fee-payments` list, `voucher_numbers`).
No migration.

---

## 1. Web app — not needed
The web already does all eight. Only change: none. (Tonight's voucher-month change stays as is.)

## 2. Mobile view (phone browser) — not needed
The web generate window and single-fee window already stack on a phone; no layout gap was found here.
The gaps are all in the native app.

## 3. Mobile app — the work

### Step A — Class or school ("bulk") tab

**A1. Batched run with progress (gaps 5, 6).**
- New `mobile/services/feeGenerationBatches.ts`: a port of the web's `useBatchedMonthlyGeneration.js`
  as plain functions + a `useBatchedMonthlyGeneration` hook in `mobile/hooks/useFeeGeneration.ts`.
  Same loop: `generate_monthly` with `batch_offset`/`changed_before` until `next_offset` is null, then
  `issue_kuickpay_bills` with `batch_offset` until done (skipped when Kuickpay is off). Same retries for
  network blips, "Retry from here" on failure, totals added up across batches.
- Annual stays one request (it already is on the web).
- A note "Keep the app open until it finishes", like the web. (`expo-keep-awake` is not a dependency;
  no new native package for this.)

**A2. Progress panel** — new `components/finance/GenerationProgressCard.tsx`: two steps
("Creating fee records 120/450 students", "Issuing Kuickpay numbers 80/450"), spinner, error box with
"Retry from here". Generate button disabled while running; back navigation asks to confirm.

**A3. "Issue missing numbers" (gap 6)** — when the preview reports `missing_kuickpay_numbers > 0`, show
the same amber card as the web ("16 students have December 2026 records but no Kuickpay number") with an
"Issue missing numbers" button that runs only step 2.

**A4. Fuller preview (gap 7)** — in the Preview card add:
- amber line "N students have no fee structure and will be skipped";
- per optional category "X of Y students enrolled" (data already in `preview.categories`);
- for annual: "Show students (first 50)" expandable list from `preview.students`.

**A5. Done panel (gap 8)** — replaces the toast: counts (created, updated, recreated, already there,
protected, no fee structure, not enrolled, Kuickpay issued/skipped/failed), then buttons
"Print vouchers for December 2026" (opens the existing `VoucherSheet` for that month and scope),
"Open Fee Collection" (goes to Fee Collection on that month), "Done" (resets the form).

### Step B — One student tab

**B1. Class, then student (gap 1).** A Class select (same `useAttendanceClassOptions` list as bulk), then a
student list for that class sorted by roll number (`useStudentsPaged('', option)`), with the search box
kept as a filter on top. "Search whole school" stays possible by leaving Class on "Every class".
If opened with a student already chosen (C2), skip straight past this.

**B2. Duplicate warning (gap 2).** Once student + category + month/year are set, query `fee-payments`
(`student_id`, `fee_type`, `month`, `year`, category, `page_size=1`) exactly like the web and show the
amber "A monthly fee record already exists for this student for Tuition, December 2026" card, pointing
at the "If a record already exists" choice. Generate stays allowed (the conflict choice decides).

**B3. Amount as a field (gap 4).** Read-only "Fee from structure" input showing the amount, a small
"Student-specific fee" / "From class fee structure" label under it, the amber "No fee set" warning, and
the carry-forward hint — placed directly above "Amount received now" so both numbers sit together.

**B4. After success** — keep the toast, plus a small result card with "Print voucher" (VoucherSheet for
that student and month) and "Generate another" (clears student only, keeps class/month/category).

### Step C — Reach it from Fee Collection (gap 3)

**C1.** On `FeeCollectScreen`, for `canManage` users, a "Generate fees" button in the header row that
opens Generate Fee Records with the screen's month/year and class already set. The empty-list state gets
the same button instead of the text hint.

**C2.** On a student's fee row menu (and on a student with no record for the month — via the
"Generate fees" button's One student tab), "Generate fee for this student" opens the One student tab
with student, class, month and year filled in.

Route params: `fee-generate?mode=single&student=…&month=…&year=…&class=…`; the screen reads them once.
Roles: only where `fee-generate` is reachable today (admin/principal folder). Check whether a MANAGER
with `can_manage_finance` reaches Fee Collection without the generate route; if so, the button is hidden
for them (no new permission in this work).

### Tests (mobile, jest)
- `__tests__/feeGenerationBatches.test.ts`: batches until `next_offset` null, then bills; adds up totals;
  resumes from the failed step; skips bills when Kuickpay is off; stops when a batch makes no progress.
- `__tests__/feeGeneration.test.ts` (extend): duplicate-check params, done-panel text, route-param parsing.
- Run only these files while building; full mobile suite once at the end.

### Build order
A1-A2 (the risky one: big schools) → A3 → A5 → A4 → B1-B4 → C1-C2. Each lands with its tests.

## 4. Docs
- `docs/MOBILE.md`: a "Fee generation" bullet — batched run + Kuickpay step, entry points from Fee
  Collection, route params.
- This plan file: mark steps done as they land.
- CLAUDE.md: no convention change — not needed.

## 5. User guide
- Mobile guide steps for Generate Fee Records (the in-app guide data the app uses; same wording style as
  the web step updated today): progress bar, Issue missing numbers, Print vouchers after, Generate from
  Fee Collection, one-student flow by class.
- Guide videos: the phone "Generate fee records" video(s) go stale. Re-record only after the phone test
  and only when asked (no video per phase). Listed in `docs/GUIDE_VIDEO_HOSTING.md` as needing a retake.

## 6. Landing site — not needed
The landing site has no screenshot of this phone screen. `FeePayments.astro` says Kuickpay numbers are
"issued automatically when you generate fee records"; after A1 that becomes true on the phone too, so the
copy needs no change.

---

## Release
Phone-only change → ships in the next APK. No backend deploy needed for this work.
Not verified on a device until the phone test.
