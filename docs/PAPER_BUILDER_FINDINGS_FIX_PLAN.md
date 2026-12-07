# Fix plan for the Paper Builder demo findings

Status (2026-12-07): **approved and built, uncommitted: W1-W3, S1, S3, W7a/b, D1, D2 (web, server, phone code; phone not tested on a device), step 5. W6 was not a bug (the paper opens on Fill questions). Open: S2 (reproduced: with the page scrolled to the bottom, Curriculum Coverage pushes the form top to -216 px at 1366x768 and 1920x1080), checking the two videos, the docs.** Covers every item in
`PAPER_BUILDER_DEMO_FINDINGS.md`. No database change and no new package in any step.

## Before any work: what is disturbing the servers
Checked 2026-12-07, 8:55 PM:
- **Nothing had restarted the scratch servers.** Web 3100 had run since 7:27 PM; backend 8100 since 8:05 PM, when I
  restarted it myself to load the tab fix. Standby broke the takes.
- **Another session's work is in this folder.** Phone files for Word papers and marks by question were being saved until
  8:53 PM. A save under `frontend/src` reloads the recording page at once; phone files do not.
- **My stopped recording had left processes running** that would have gone on to record. Stopped.

Any other session that starts a scratch server would also use the same test database file. Step 5 removes these risks.

## Already fixed (nothing to do, not retested today)
| Finding | State |
|---|---|
| Bugs 0 to 7 (title, number boxes, form under top bar, preview, empty rows, Try again, subtitle, labels) | Built 2026-11-18 / 22 |
| Faster 1 to 6 (type them all, count 1 to N, Enter picks, picture names, one subject, marks) | Built, except the Play Group starter, which you decided to skip |
| W1 tab in the AI reply | Fixed 2026-12-07, uncommitted, 36 tests pass |

## Step 1: bugs (web + shared rules)
| Item | Cause (checked in the code) | Fix | Size |
|---|---|---|---|
| **W2** empty first row in Count and write blocks Ready | `itemsFromPictures` treats a row as filled because it holds `count: 3`. The existing test misses it: it empties the row first | A row with no picture and nothing else typed counts as empty. Test with the real starting row | Small |
| **W3** "still to fill" does not say which | The server already sends the list; `statusErrorMessage` shows only the first line | Show the list in the amber box Print already uses, for papers and worksheets | Small |
| **S1** Paper Setup is an empty form when the paper fails to load | `paperBuilderResumeDraft` has no error state. A teacher could type into the empty form | Error message and Try again instead of the form; no autosave until the paper is loaded | Small |

## Step 2: small improvements (web)
| Item | Fix | Size |
|---|---|---|
| **W6** saved Word paper opens on Setup | Open it on Fill questions. Other papers open as today | Small |
| **S2** top of a long form is cut off | Reproduce first at 1366x768 and 1920x1080, then keep the form inside the window | Small |
| **S3** "Total" column of the office-use table cut in the preview | Check first: the preview was rebuilt since. Fix only if still there | Check |

## Step 3: fewer clicks (web)
| Item | Fix | Size |
|---|---|---|
| **W7a** one picker per picture | Add the type-the-names box to Name the pictures and Circle, tick or colour | Medium |
| **W7b** Number bonds and Column sums need a click per part | Show the fields of all of them together when the row is chosen | Medium |
| **S4** nine picker openings in Structure | No build: "+ Add questions" already takes several types at once. The old video added them singly by choice | None |

## Step 4: your decisions
- **D1 (W4) Marks Entry for subject teachers.** The server's exam lists already include a subject teacher's own subjects;
  the page's class list does not. *Recommended: yes*, own subjects only. First confirm the save check allows the same and
  refuses other subjects and sections; add tests. Medium.
- **D2 (W5) Structure step for worksheets.** The structure screen already knows about worksheets; the page does not use it.
  *Recommended: yes, optional*, through the "Plan the structure first" button; new worksheets still open on Fill. Medium.

## Step 5: make recording safe (tools only, no app code)
1. Record a **built copy** of the web app, so saving a file cannot reload the page mid-take.
2. Give the recording its **own copy of the test database**.
3. Stopping a recording must also end everything it started.
4. Check before each take that the PC is kept awake; stop at once if the sign-in page appears.
5. Recorder: scroll the form column and the Full size page properly; force IPv4 only if the voice fails again.

## Where each change lands
1. **Web app:** steps 1 to 4, in `pages/examinations` and its `blocks` folder; server tests (and any server change) for D1.
2. **Mobile view:** check the new box, list and error at phone width; By question already has a phone layout.
3. **Mobile app:** W2 reaches it through the shared rules file. W3, W6, W7 and D1 need the same change in the phone screens;
   D2 too if chosen. **Only after the other session finishes**, as it is editing those screens.
4. **Docs:** mark items done in the findings file; `FRONTEND_PAGES.md` for D1/D2; `MOBILE_QA.md` phone checks.
5. **User guide:** Worksheets steps for W7 and D2; Marks Entry steps for D1. The two videos are recorded last.
6. **Landing site:** not needed; these are fixes inside features it already describes.

## Order
1. The other session finishes or pauses.
2. Steps 1 and 2, then step 3, then D1/D2 if approved. Touched test files only, plus one browser check per item.
3. Phone changes; your phone test.
4. Step 5, then both videos, with the W2 workaround removed from the script.

The videos need step 1 and step 5. Steps 2 to 4 change screens shown in them, so doing those first avoids a re-record.
