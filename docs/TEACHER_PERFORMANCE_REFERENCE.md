# Performance Score Feature — Reference Design

A portable description of the **Teacher Performance Report** built in EducationAI, written so another
app can build the same kind of system for its own people (staff, agents, drivers, sales reps, etc.).

The full build plan with all decisions is in `docs/TEACHER_PERFORMANCE_PLAN.md`. Code lives in
`backend/hr/performance/` (Django). This file explains **how it works and why**, not line by line.

---

## 1. What it does in one paragraph

Every person is scored 0–100 on the work they actually did in the app, compared with the work that was
**due** from them, for a month or any date range. The score is made of several measures (in
EducationAI: ten), each worth a weight. Admins see a ranked list, a per-person breakdown with the exact
items that were missed, and can export PDF / Excel. Each person sees their own score, band and position
(not other people's). An info button everywhere explains the rules using the real numbers from settings.
Finished months are frozen as snapshots so they never change later.

---

## 2. The core rules (copy these — they are what make it fair)

1. **Every measure is `done ÷ due`**, never a raw count. Someone with 2 classes and someone with 8 are
   compared fairly.
2. **Measure not applicable → drop it and rescale.** If nothing was due for a person on a measure (or its
   weight is 0), it is left out and the other weights are rescaled so they still total 100.
3. **Off days and approved leave remove "due".** Holidays (school calendar) and the person's approved
   leave never count against them. Also nothing before their joining date.
4. **Only days up to today count.** Future days in the range are not due yet.
5. **"Not yet due" grace.** An item still inside its deadline and not done is left out. Done items always
   count.
6. **Timeliness: late earns half.** Done within the deadline = full credit (1.0); done late = 0.5.
   Special case (attendance): before the cut-off time = full, later the same day = half, a later day = 0.
7. **Count-type targets are capped** (e.g. "2 homework per subject per week") so spamming empty records
   does not raise the score, and only *published / complete* items count.
8. **Weekly / monthly targets are pro-rated by working days** (6 per week, 26 per month), so a holiday
   month asks for less.
9. **Outcomes are information, not score.** Things the person does not fully control (student results,
   syllabus coverage, leave days) are shown next to the score but never change it.
10. **Score by responsibility, record the actor.** The person *responsible* (e.g. class teacher) owns the
    task whoever pressed the button; a `marked_by` / `entered_by` column records who actually did it,
    shown as information.

---

## 3. The scoring maths

```
measure_score   = min(100, 100 × credit / due)          # None if due == 0
credit          = Σ (1.0 if on time, 0.5 if late)        # per done item
applicable      = measures with a score and weight > 0
effective_weight= weight / Σ(applicable weights)
overall         = Σ measure_score × effective_weight
band            = highest band whose min ≤ overall       # 90 Excellent, 75 Good, 60 Fair, 0 Needs attention
rank            = competition ranking (1, 2, 2, 4); people with no score are unranked
quickest_wins   = top 3 measures by lost points = effective_weight × (100 − score) / 100
```

Reference implementation: `backend/hr/performance/scoring.py` (about 120 lines, framework-free — easy
to port to any language).

---

## 4. The ten measures in EducationAI (an example set)

| Measure | Due | Done | On time if | Weight |
|---|---|---|---|---|
| Class attendance marked | working days × sections they are class teacher of | days with records | first record before 11:00 (half same day after) | 20 |
| Lesson plans | timetable periods × working days | published plans (max 1 per period) | created on/before lesson date | 15 |
| Exam marks entered | students × exam subjects they teach | marks or absent entered | within 7 days of exam | 15 |
| Own attendance | working days − leave | Present 1, Late/Half 0.5 | — | 10 |
| Homework | target per class-subject per week (2) | published, capped | — | 10 |
| Grading | submissions received | graded | within 3 days | 10 |
| Messages answered | incoming messages that need a reply | replied threads | within 24 hours | 5 |
| Question papers | 1 per class-subject per month | ready/published, capped | — | 5 |
| Content entered | 10 blocks per month | created + edited, capped | — | 5 |
| Login days | working days | days with sign-in or token refresh | — | 5 |

**For a new app:** pick 5–10 measures that are (a) recorded in the app with a timestamp and an owner,
(b) have a clear "due" you can compute, (c) are in the person's control. Typical shapes:

- **Deadline task** — due = items assigned; done = completed; on time = before deadline.
- **Daily duty** — due = working days; done = days it happened; on time = before cut-off time.
- **Target count** — due = target × (working days ÷ 26); done = count, capped at due.
- **Response time** — due = incoming requests; done = replied; on time = within N hours.
- **Presence** — due = working days; done = days active.

---

## 5. Data model

**Config — one row per tenant (organisation / school)**, created with defaults on first read:

```
weights               JSON  {measure_key: number}, must total 100
<per-measure knobs>         cutoff_time, deadline_days, reply_hours, targets per week/month ...
bands                 JSON  [{key, label, min}], one band must start at 0
show_rank_to_people   bool  (default on) — people see "5th of 22", never others' names
enabled               bool
updated_by, timestamps
```

**Snapshot — frozen result per person per period:**

```
tenant, person, period_start, period_end, overall_score, rank, out_of,
breakdown JSON (the full per-measure result incl. missed items),
config_used JSON (settings at the time), computed_at
UNIQUE (tenant, person, period_start, period_end)
```

**Attribution columns added to existing tables** (nullable, filled from now on, no backfill):
`marked_by`, `entered_by`, `created_by` — so the report knows who did what.

**Activity marker:** `UserActiveDay` (one row per user per day), written on sign-in **and on token
refresh**, because apps that refresh tokens silently never produce a new "login event". Cached so it
inserts at most once per user per day.

---

## 6. Server design

```
performance/
  periods.py    working days (calendar off-days, weekends), approved leave, pro-rating helpers
  metrics.py    one function per measure; each returns, for the WHOLE tenant at once:
                {person_id: {due, done, on_time, credit, missed: [up to 30 items]}}
  scoring.py    measure score, rescaling, overall, bands, ranking, validation of weights/bands
  explain.py    info-button text built from the tenant's config + "quickest wins"
  info.py       unscored information figures
  service.py    compute(tenant, start, end, person_ids=None) -> ranked report
  snapshots.py  freeze_month(), report_for() (snapshot if whole past month exists, else live)
  export.py     PDF + Excel
```

Key implementation points:

- **A shared `Context`** is built once per report: tenant, range, "now" in the tenant's **time zone**,
  config, the list of scored people, calendar, leave. Every metric reads from it.
- **No per-person query loops.** Each metric does a few grouped queries for the whole tenant and works
  in memory. (Report takes ~5 s for a school against a remote DB.)
- **Rank always across the whole tenant**, even when one person's report is requested, so the position
  is true.
- **Cut-off times compare in the tenant's local time**, not UTC.
- **Missed items list** per measure (dates late/missing, pending items) is what makes the report
  actionable — keep it, but cap it (30).

### Endpoints

| Method | URL | Who | Returns |
|---|---|---|---|
| GET | `/performance/?start=&end=` | admin / manager | ranked list (missed items stripped) |
| GET | `/performance/{id}/?start=&end=` | admin / manager | full breakdown + missed items |
| GET | `/performance/my/?start=&end=` | the person | own breakdown; rank only if allowed |
| GET/PUT | `/performance/config/` | admin | settings (validate weights = 100, bands) |
| GET | `/performance/explainer/` | any signed-in staff | info-button content |
| POST | `/performance/export/` | admin / manager | PDF or Excel (`start`, `end`, `format`) |

All tenant-scoped and module-gated. A person can never read another person's report.

### Monthly snapshot job

Scheduled job at 03:15 on the 1st: for every enabled tenant, compute last month and store snapshots
(re-freeze replaces the month's rows), then send each person an in-app message with score (and position
if rank is visible). Keep a manual command too (`--month YYYY-MM`, `--tenant ID`) in case the scheduler is
not running. Why snapshots: role/assignment tables keep no history, so a past month computed live would
change after reassignments.

---

## 7. Screens

**Web — admin page:** month picker or custom range → ranked table / card view (rank, score, band pill,
quickest wins) → click a person → detail: one bar per measure (due / done / on time / effective weight),
non-applicable measures greyed, list of missed items, "frozen on" note for snapshots, Export PDF / Excel.
**Settings tab:** weights with a live total (save blocked unless 100), cut-off, deadlines, targets, bands,
rank visibility.

**Web — the person:** dashboard card (this month's score, band, position, 3 quickest wins, info button,
link) + own detail page.

**Info button:** hover / focus / tap opens a popover on web; on mobile a bottom sheet. Content from
`explainer/`, e.g. "Mark attendance before **11:00 am**. Later the same day earns half." plus each
measure's weight, the general rules and "your quickest wins".

**Extra:** "Start appraisal from this report" pre-fills a performance-review form (suggested rating =
score ÷ 20, rounded 1–5; quickest wins go into "areas to improve"). Passed in router state, not URL.

**Mobile app:** person's home card + My Performance screen; admin list + detail + export via share sheet.
Settings stay web-only.

---

## 8. Tests worth copying

- One test file per measure, plus scoring, permissions, snapshots, export.
- Must-cover cases: off day excluded; approved leave excluded; non-applicable measure rescales weights;
  late earns half; after-cut-off attendance half / next day zero; target cap; "not yet due" left out;
  person cannot read someone else's report; another tenant's data never leaks; frozen month equals live.
- Frontend: list page, weights form (total must be 100), info popover.

---

## 9. Build order (phases that worked)

1. **Server:** attribution columns + activity marker, periods, all metrics, scoring, live endpoints,
   explainer. Check results by hand for 2 people.
2. **Web admin:** list, detail, settings, info button.
3. **Person view + snapshots + notification + export.**
4. **Mobile, appraisal pre-fill, information figures, docs and user guide.**

## 10. Questions to settle first in a new app

1. Which 5–10 actions are recorded with an owner and a timestamp? Which need a new `*_by` column?
2. What is "due" for each, and what is the deadline / cut-off?
3. What is a working day (weekends, holiday calendar, leave)? Which time zone?
4. Who is scored (role flag, active status)? Who can see what (own score, own rank, others)?
5. Default weights and bands.
6. Does the app write anything on silent token refresh, or do you need an "active day" marker?
