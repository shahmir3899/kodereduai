# Paper Builder release: deploy order

Written 2026-12-07. The user deploys; nothing here has been run. Phone tests: `MOBILE_QA.md` 6t.

## Where things are
- **Server:** commit `d11977ad` (through Question Parts Phase 7) is pushed, and `D:/personal` points at it.
- **App:** the last build is 1 December (`87d30838`), before Phases 6 and 7.
- **Not committed:** the Word drawings font (step 6). The tree also holds unfinished Word-paper work from elsewhere.
- **Database:** no migrations since the 1 December app.

## 1. Now: hold the new scan back
On Render set `PAPER_SCAN_SHAPE=blocks` and let it restart. The 1 December app (and a website from before today) does not
give scanned numbered questions the keys a save needs, so each autosave files them in the question bank again until the
paper is reopened. With `blocks`, scans work as they did before. Remove it in step 5.

## 2. Server
1. Commit the font together with the code that needs it: `paper_blocks/scene.py`, `paper_blocks/fonts/FiraSans-*.ttf`,
   `paper_blocks/fonts/OFL-FiraSans.txt`, `test_paper_fonts.py`. **Without the files, a Word download with a drawing fails.**
   Leave the unfinished Word-paper files out (no `git add .`, and not `push-all.bat`).
2. Push, then move the `EducationAI` pointer in `D:/personal` and push that. Render builds it.
3. Check the build log installed `latex2mathml`, and that `GEMINI_API_KEY` is set (without it, scans use Groq and the old
   question types).
4. Download one paper with a fraction and a drawing as Word: the fraction is real and the drawing's letters look right.

## 3. App
1. Restore the lock file, deleted in `3caa21df`; the build script stops without it. `mobile/package.json` has not changed
   since, so the 1 December copy is right: `git checkout 87d30838 -- mobile/package-lock.json`, then commit it.
2. Run `mobile/build-apk.bat nogit`. Without `nogit` the script also commits, merges and pushes.
3. Install it on one phone and do `MOBILE_QA.md` 6t, except "Photo to paper" (held back until step 5).

## 4. Website
`npm run build` in `frontend/`, then upload `frontend/dist`. Open a paper and hard-refresh once. The landing site has no
changes.

## 5. Turn the new scan on
1. Share the new app, and ask teachers to update **before** scanning.
2. Remove `PAPER_SCAN_SHAPE` on Render.
3. Do "Photo to paper" in 6t, above all the question-bank count.

## If something goes wrong
| Problem | Do this |
|---|---|
| Scans read badly, or the bank fills with repeats | `PAPER_SCAN_SHAPE=blocks` on Render; no deploy |
| Wrong or ugly scan pictures | `PAPER_SCAN_PICTURES=library` on Render; no deploy |
| Word downloads fail | The font files are missing: add them and push |
| A converted old paper looks wrong | Backup: `C:\Users\hp\EducationAI-backups\2026-12-07-before-convert.json` (see `QUESTION_PARTS_PHASE4.md`) |

Do not run `convert_old_type_papers --apply`: it would set four empty papers' totals to 0.

## Known and left
Answer boxes pushed off rows of 7 or 8 pictures; scanned column sums stack; scanned letter-joining prints a second "=";
scanned true / false with boxes, tables and loose choice questions go to the bank as one activity; guide video 6.10 is
out of date; two phone tests fail on the new student Report page (no menu icon; a list without it).
