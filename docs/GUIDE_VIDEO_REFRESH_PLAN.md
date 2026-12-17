# Guide video refresh plan (2026-12-14)

Status: **approved 2026-12-14 with all four format proposals (short guide videos + long demo linked as "Full
walkthrough"; Word upload as its own topic 6.10b; English first, Urdu after approval; desktop + phone). R1 (Paper Builder)
done again with the new voice timing 2026-12-17, R2 (Worksheets, Upload a ready paper) done 2026-12-16; both not
committed and not uploaded. Next = R3 (Fees), then R8 (Exams).** Paper and worksheet videos have **no time limit** (user, 2026-12-15):
never trim them for length.

**Voice timing (user, 2026-12-15):** voice and action start together, the next step waits for the slower one, and many small
steps make one video (the default in the web-demo-video skill since 2026-12-15, `style.sync: "together"`; example `docs/media/_authoring/sync_sample.py`). All
new takes use it. R1 was first recorded the old way (up to 44 s of silence after a line) and recorded again on 2026-12-17: **the
R1 files in `media/guide` are the new ones and may be uploaded.** Of 79 saved takes, 29 have a silence over 15 s: fix those when their batch comes up.

Why: the 79 published guide videos were recorded 2026-10-24 (desktop) and 2026-10-26 to 11-03 (phone). Since then
117 commits and a large uncommitted tree changed several pages the videos show. Paper Builder, Worksheets and Word
upload changed the most, and the Dec demo videos for them are not in the guide.

## How the list was made

For each `ready` video in `frontend/src/data/guideVideos.json`: the date of `media/guide/<id>.en.mp4` (and `.en.m.mp4`),
the page(s) its guide topic links to (`userGuide.json` href → `App.jsx` route → page file + its local imports), then
lines changed in those files by git since that date plus uncommitted changes.

Limits: line counts are a pointer, not proof (a refactor can change many lines and nothing on screen). The desktop files
all show 2026-10-24, which may be a copy date; some changes may be older than counted. Backend-only changes are not counted.

## Rule before any take

Record a page only once its feature is final. Most of the features below are **uncommitted**. A video of an unfinished
page has to be made again. So each batch starts with: is this page committed and deployed (or about to be)? If not, wait.

## Format decisions (need the user's answer)

1. **Length.** Guide videos are 60-140 s each. The Dec Paper Builder demos are 4-11 min. Proposal: short guide videos for
   the guide, and the long demos linked from the topic as "Full walkthrough" (no new player work if added as a link only).
2. **Word upload: own topic or not.** It is now one step inside 6.10. Proposal: a new topic 6.10b "Upload a ready paper
   (Word)" with its own video, so 6.10 stays short.
3. **Urdu.** Same as before: English take first, the user approves, then Urdu is dubbed from the master take.
4. **Phone versions.** Every video gets desktop + phone (`--master --device mobile`) as before.

## Batches

Each batch: scan the page and fix bugs found (as in earlier batches), update the scenario, short `--only` test,
English takes (desktop + phone), user approves, Urdu render, publish to `media/guide`, update seconds in
`guideVideos.json`, update guide text if steps changed. 2-3 videos per batch, new session per batch (token rule).

### R1 - Paper Builder (re-record)
| Id | Section | Why |
|---|---|---|
| `ch6-question-paper-builder-and-question-papers` | 6.10 | ~2,200 lines, 10 commits. Video shows the old flow (Paper Structure → marks warning → Type manually). Now: Setup → Structure → Fill, parts, answer key, Word download. |

Scenario: start from `docs/media/_authoring/paper-builder-pg-math-v3.json`, cut to the guide length.
Seed: `seed_paper_demo.py`. Recording: `start_recording.sh` + `run_both.sh`.

**Done again 2026-12-17 (new voice timing).** Desktop 5:09, phone 5:28, English and Urdu, over the same 12 files in
`media/guide`. 65 small steps, longest silence 5.2 s. Lines: `docs/media/_authoring/R1B-PLAN.md` (the scenario reads them
from there); actions: `r1b_scenarios.py`. The guide text did not change.

**First take 2026-12-15 (replaced).** Desktop 4:48, phone 5:49, English and Urdu, in `media/guide` under the same names. New scenario
`guide-paper-builder` in `make_videos.py` (the v3 scenario above was not reused). Guide steps 1, 2 and 12 reworded.
"Full walkthrough": the link is built (`walkthrough: {file, seconds}` in `guideVideos.json`) but not used, because the long
demo shows a real school's name and question forms from before 2026-12-07.

Traps: full list in `docs/media/_authoring/PROMPT-R2.md`. The main one: phone slides and captions were drawn empty in
the phone videos until 2026-12-15 (fixed in the web-demo-video skill). Older phone videos still have blank slides.

### R2 - Worksheets and Word upload (new videos)
| Id | Section | Why |
|---|---|---|
| `ch6-worksheets` (new) | 6.11 | Topic has no video. Base: `worksheets-maths-english.json` (12-08), shortened. |
| `ch6-upload-word-paper` (new) | 6.10b (new topic, decision 2) | The 12-07 demo shows one file only; bulk upload of several papers was added 12-08 (`WordPaperPage.jsx`). Re-take with several files. |

**Done 2026-12-16.** English and Urdu, desktop and phone, in `media/guide` (24 files): Worksheets 9:24 desktop, 9:55 phone;
Upload a ready paper 3:55 desktop, 4:13 phone (Urdu 4:15), three files uploaded together. First batch with the voice and action
together. New topic 6.10b written; entries in `guideVideos.json`, `backend/guide_progress/catalog.json` and `userGuide.json`. Scenarios:
`docs/media/_authoring/r2_scenarios.py`; publish: `publish_r2.py`. Guide tests pass.

To go live: upload the 24 files, then deploy the web app AND the backend (the catalog counts progress), and rebuild the landing.

Desktop English uses the PC voice (Zira), as in every desktop guide video; phone English uses Aria (user kept this, 2026-12-16).

Found in the app, not fixed: in "Plan the structure first" > Add questions, searching between choices adds only the types that match
the last search ("Add 3 rows" adds fewer); the same picker says "No question type matches" under a design it found.

Traps: full list in `docs/media/_authoring/PROMPT-R3.md`.

### R3 - Fees (re-record)
| Id | Section | Why |
|---|---|---|
| `ch7-fee-setup-page` | 7.3 | ~650 lines: Optional Fees tab, per-category monthly grid. |
| `ch7-recording-payments` | 7.6 | ~610 lines on Collect Payments: vouchers (+400), Kuickpay, edit payment. |
| `ch7-creating-individual-fee-records` + `ch7-bulk-operations` | 7.4, 7.7 | Same page; check frames first, re-record only if the shown part changed. |

### R4 - Students (re-record)
| Id | Section | Why |
|---|---|---|
| `ch2-step-3-add-students` | 2.3 | ~720 lines: bulk delete, parent links drawer, bulk import. |
| `ch19-creating-student-user-accounts` | 19.3 | Same page as 2.3. |

### R5 - HR and LMS (re-record)
| Id | Section | Why |
|---|---|---|
| `ch8-staff-documents` | 8.9 | ~940 lines: image-only upload with scanning. |
| `ch12-creating-lesson-plans` | 12.2 | ~750 lines. |
| `ch8-staff-attendance` | 8.7 | New Monthly view (+270). |

### R6 - Check first, re-record only if the screen differs
`ch2-school-setup-wizard` (2.7, Students step +261),
`ch8-payroll-processing` (8.5), `ch6-step-7-monthly-skill-behaviour-assessments` (6.8).
Check: one contact sheet of the current video next to the current page. No take unless they differ.

### R8 - Exams (re-record, added 2026-12-15)
One batch, so the five videos show the same exams and the same wording. English first, Urdu after approval.

| Id | Section | Takes | Why |
|---|---|---|---|
| `ch6-step-2-create-exam-types` | 6.2 | desktop + phone | Exam or Test choice, usage line on each card. |
| `ch6-step-3-create-an-exam` | 6.3 | desktop + phone | Exams and Tests tabs, "Create a test", all classes ticked at the start (the video tells people to tick one), off days, paper status. |
| `ch6-step-4-enter-marks` | 6.4 | desktop + phone | Counts, Announce Results, unsaved marks warning, marks by question with remarks. New on screen: decimals kept as typed (2.5, 2.7) and "Use at most 2 decimals"; in Total only, "By question: 48.5" and the "Delete question marks?" box with **Keep question marks**. Both scripts say marks can be edited only until the results are published or announced: wrong now, they stay editable. |
| `ch6-step-5-view-publish-results` | 6.5 | desktop + phone | Least urgent: its steps still work. New on the Exams page: "Ready to announce", "12 of 130 marks missing", **See what's missing**, and "Ready: ... Not ready: ..." on the group. The video does not say why Announce can be grey. |
| `ch6-step-6-generate-report-cards` | 6.6 | **phone only** | The script says the newest ticked exam decides the result and unticks Weekly Quiz. A test is no longer ticked by default beside an exam and never decides the result then. The desktop video is still right. |

- **Wait for:** `EXAM_OR_TEST_PLAN.md`, `MARKS_ENTRY_PARITY_PLAN.md` and `ANNOUNCE_RESULTS_AND_DECIMAL_MARKS_PLAN.md` all
  finished and deployed. The last one changes Marks Entry and the Exams page again, so recording earlier means doing 6.4 twice.
- **Seed:** Weekly Quiz must be of a Test type, and one class needs all its marks in so Announce Results opens.
  For 6.5 a second class needs a few marks missing, with one student half-filled by question. For 6.4 one student needs a
  decimal total from questions. Demo data only: announcing notifies parents.
- **Record 6.5 right after 6.4**, with the same class and exam: enter marks, see what is missing, complete them, announce.
- **Checked, no change needed:** 5.3 Promotion, 6.7 Weighted Average, 15.2 Child's Information, 16.6 My Results.

### R7 - New topics (guide text first, then video)
These have no guide topic or no video. Each needs its topic written (web + phone sentences) before recording.
| Feature | Where it would go |
|---|---|
| Monthly fee generation (batches with progress bar) | Chapter 7, new topic |
| Fee vouchers and Kuickpay bills | Chapter 7, new topic (7.10 covers online payments only) |
| Exam off days | 6.3 step or new topic |
| Teacher Performance Report | 8.13 (topic exists, no video) |
| Aura assistant | AI Features chapter, new topic |
| Parent: fees and Kuickpay bill | 15.x, new topic |

### Left over from before (unchanged)
- Hostel 17.2-17.4: phone versions missing.
- Face attendance 4.2, 4.3: still parked (page reworked 2026-11-10, so new scenarios when it resumes).
- Phone-app (`.a.`) variant: none exist. Out of scope here.

## Not needed now (about 45 videos)
Library, Hostel, Transport, Inventory, most HR, Promotion, Grade Scale, Subjects, Classes,
Timetable, Attendance, Notifications, Admissions, Calendar, Accounts (< 100 lines changed, mostly toasts and fixes).

## Surfaces
1. **Web app** - not needed: no app code planned. Bugs found during a page scan are fixed per batch, as before.
2. **Mobile view** - every video gets a phone take (`.m.`).
3. **Mobile app** - not needed: guide videos play in the app from the same host; no `.a.` recordings planned.
4. **Docs** - this file; `GUIDE_VIDEO_HOSTING.md` unchanged; status kept here per batch.
5. **User guide** - the point of this plan: new entries in `guideVideos.json`, text updates in `userGuide.json`
   (new topics R2/R7, changed steps per batch).
6. **Landing site** - it shows guide videos from the same host. Re-recorded files keep their names, so nothing to do;
   new ids (R2, R7) need a landing rebuild if the landing lists videos.

## Rollout
Upload changed files to `m3d1a.educationai.pk/guide/` (same names; browsers may cache old copies up to 7 days).
New ids: upload, then rebuild and deploy the main app (and the landing if it lists them). Nothing pushed without approval.

## Order
R1 → R2 (the features the user named), then R3 (Fees), then R8 (Exams, once its three plans are deployed; order decided by the user 2026-12-16), then R4, R5, R6, R7. Each batch waits on its feature being committed.
