# Monthly backup to this PC: plan (2026-12-14)

**Status (2026-12-14):** built and first backup taken (`D:\Backups\EducationAI\2026-12-14`, 75 MB, check OK). How to run and restore: `docs/BACKUP_AND_RESTORE.md`. Monthly task installed (next run 2027-01-01 10:00). The first `--test-restore` passed: 215 of 215 app tables matched, and the 14 restore messages were all about Supabase's own extensions.

**Decided (2026-12-14):** plain folders (no password zip), automatic run on the 1st of each month, keep the last 12.

## Why

On 2026-12-01 a principal's term delete erased a school's exams and marks, and there was no copy to bring them back from.
A monthly copy of everything on this PC means such data can be found and put back by hand.

## What we have (checked 2026-12-14, read-only)

- Database: Supabase Postgres **17.6**, **100 MB**, 11 schools. It holds the app's 215 tables plus Supabase's own `auth` and
  `storage` tables. The same database also serves the other app on port 8000, and a whole-database copy covers it too.
- Files: Supabase Storage bucket `atten-reg`, **1,216 files, 70 MB** (documents, photos, uploads).
- On this PC: PostgreSQL **18** tools (`C:\Program Files\PostgreSQL\18\bin`, not on PATH) and Docker are installed.
  `pg_dump` 18 can copy a version 17 server.
- Disk: **C: is 97% full (10 GB free)**, D: has 521 GB free. So backups go on **D:**.

## What you will do each month

Double-click `scripts\backup\backup_now.bat` (or run it in PowerShell). It takes a few minutes and ends with a short
report: where the backup is, its size, and "Backup checked: OK".

## What the script does

1. **Database:** `pg_dump` in custom format (`database.dump`) of the whole database. It connects through Supabase's
   *session* pooler (the same host, port 5432) because the app's transaction pooler (6543) can break a dump. The password
   is taken from `backend/.env` and passed only through the `PGPASSWORD` environment variable. It is never printed or
   written to the backup folder.
2. **Files:** downloads every file in the `atten-reg` bucket, keeping the same folder layout, using `SUPABASE_URL` /
   `SUPABASE_KEY` from `backend/.env`.
3. **Check:** `pg_restore --list` must read the dump. The number of rows in every table and the number and size of
   files are saved in `manifest.json`, with a SHA-256 for the dump, so next month's report can say, for example, "exams: 1,240
   → 1,310". A sudden drop is the sign of a mass delete.
4. **Report:** prints the summary and lists any table whose rows fell by more than 10% since the last backup.

Output, one folder per run:

```
D:\Backups\EducationAI\2026-12-14\
    database.dump        ~30-60 MB (compressed)
    files\...            ~70 MB
    manifest.json        row counts, file list, sizes, checksums
    backup.log
```

## Optional: test restore (recommended every few months)

`backup_now.bat --test-restore` also starts a throwaway Postgres 17 in Docker, restores the dump into it, compares row
counts with `manifest.json`, then removes the container. This is the only real proof that a backup can be used.

## Getting data back after an incident

New `docs/BACKUP_AND_RESTORE.md` (short, step by step):
- **Never restore over the live database.** That would roll back every school's work since the backup.
- Restore the backup into a local Docker Postgres. Find the lost rows (e.g. one school's exams and marks for one
  term), export just those, and put them back with a script you approve first. This follows the existing rule that writes to
  Supabase need approval.

## Safety of the backup itself

The backup holds every student's and parent's personal data, phone numbers, fee records and password hashes.
- It stays on D:, **outside the git repo**, so it can never be committed.
- **Decided:** plain folders on D:, no password zip, because they are simpler to restore. Anyone who can use this PC can read
  them, so keep the PC's own login locked.
- Keep a second copy away from this PC (an external drive, or your own Google Drive), so one disk failure doesn't lose
  both the live data and the backup.

## Keeping old backups

Keep the **last 12 monthly backups** (about 1.5 GB in total). The script deletes older backup folders only after the new backup
has passed its check. It never touches anything else.

## Reminder

**Decided: automatic.** A Windows Task Scheduler entry ("EducationAI monthly backup") runs the script on the 1st of each month
at 10:00. If the PC is off then, it runs at the next start-up ("run as soon as possible after a missed start"). Each run leaves
its report in `backup.log` in its folder. A failed run also leaves `D:\Backups\EducationAI\LAST_BACKUP_FAILED.txt`, which the next
successful run removes. The task is created by `scripts/backup/install_schedule.ps1`, which you run once.

## Files to add

- `scripts/backup/backup_supabase.py`: the work (Python, uses only what is already installed: `psycopg2`, `requests`).
- `scripts/backup/backup_now.bat`: double-click wrapper.
- `scripts/backup/install_schedule.ps1`: run once to create the monthly task (and `-Remove` to delete it).
- `docs/BACKUP_AND_RESTORE.md`: how to run, check and restore.
- `.gitignore`: no change needed, because the backups live outside the repo.

## The six surfaces

1. **Web app:** not needed. This is a tool on your PC, not an app feature.
2. **Mobile view:** not needed, for the same reason.
3. **Mobile app:** not needed, for the same reason.
4. **Docs:** new `docs/BACKUP_AND_RESTORE.md`, plus one line in `docs/ENV_AND_DEPLOYMENT.md` and CLAUDE.md pointing to it.
5. **User guide:** not needed. Schools don't run it; only you do.
6. **Landing site:** not needed.

## How it will be tested

- Run it once for real, which only reads from Supabase, and check the report and the folder.
- Run `--test-restore` once to prove the dump restores and the row counts match.
- Small unit tests for the parts that don't need the network: building the session-pooler address from `DATABASE_URL`,
  the "rows fell by more than 10%" comparison, and choosing which old folders to delete.
