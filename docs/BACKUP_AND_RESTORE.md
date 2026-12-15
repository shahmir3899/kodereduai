# Backup and restore

A monthly copy of all live data is kept on this PC in `D:\Backups\EducationAI`. That means the Supabase database and every
file in the `atten-reg` storage bucket. It exists because on 2026-12-01 a principal's term delete erased a school's exams
and marks, and there was no copy to bring them back from. How it was decided: `docs/BACKUP_PLAN.md`.

The backup **only reads** from Supabase. Nothing is ever written there.

---

## Quick start

| I want to... | Do this |
|---|---|
| Back up now | Double-click `scripts\backup\backup_now.bat` |
| Back up and prove it restores | `scripts\backup\backup_now.bat --test-restore` (Docker Desktop must be running) |
| See the last result | Open the newest folder in `D:\Backups\EducationAI` and read the end of `backup.log` |
| Check the monthly task | `Get-ScheduledTask -TaskName 'EducationAI monthly backup' \| Get-ScheduledTaskInfo` |
| Run the monthly task now | `Start-ScheduledTask -TaskName 'EducationAI monthly backup'` |
| Set the task up again | `powershell -ExecutionPolicy Bypass -File scripts\backup\install_schedule.ps1` |
| Remove the task | `powershell -ExecutionPolicy Bypass -File scripts\backup\install_schedule.ps1 -Remove` |
| Get lost data back | See **Getting data back** below. Never restore over the live database. |

All commands run from the repo folder `D:\personal\EducationAI`, in PowerShell.

---

## How it runs

### Automatically, every month
The Windows task **"EducationAI monthly backup"** (installed 2026-12-14) runs `backup_now.bat --scheduled`:
- on the **1st of each month at 10:00**;
- if the PC was off then, **at the next chance** after it starts;
- **as you, only while you are logged in**, because it needs your `backend\.env` and Python, and no password is stored;
- on battery too, with a 2-hour limit.

`--scheduled` only stops the window from waiting for a key press. Otherwise it's the same as running it by hand.

### By hand
Double-click `scripts\backup\backup_now.bat`. A window shows the progress and waits for a key at the end. It takes about
5-10 minutes: the database dump takes about 2 minutes, and the 1,216 files take 1-7 minutes depending on the connection.

Or run the script directly:

```powershell
python scripts\backup\backup_supabase.py                    # normal backup
python scripts\backup\backup_supabase.py --test-restore     # backup, then prove it restores (Docker Desktop running)
python scripts\backup\backup_supabase.py --dest E:\Backup   # into another folder
python scripts\backup\backup_supabase.py --keep 24          # keep 24 backups instead of 12
```

### Test restore (do it every few months)
`--test-restore` starts a throwaway `pgvector/pgvector:pg17` container in Docker on port 55432 and restores the dump into it.
It checks that **every app table has the same number of rows** as Supabase, then removes the container. The image (686 MB,
on C:) is downloaded the first time. Delete it with `docker rmi pgvector/pgvector:pg17` if C: gets full; it downloads again
next time. The monthly task never needs Docker.

---

## What a backup holds

One folder per run, named by date. A second run on the same day gets the time added, e.g. `2026-12-14_210604`:

```
D:\Backups\EducationAI\2026-12-14\
    database.dump            the whole database (pg_dump custom format): app tables, auth and storage records
    files\...                every file of the atten-reg bucket, same paths as in the bucket
    manifest.json            row count of every table, file list with sizes, dump checksum, comparison with last backup
    backup.log               what happened, and the report
    test_restore_errors.log  only with --test-restore: messages from the restore
```

- The first backup (2026-12-14) was **75 MB**: a 5 MB dump, 1,216 files (70 MB), 252 tables, 831 students and 3,354 marks.
- The **last 12 good backups** are kept, about 1 GB. Older ones, and failed runs older than the newest good one, are deleted, but
  only after a new backup has passed its check, and only folders whose names this script made.

**Not in the backup** (kept elsewhere): the code (git/GitHub), Render and Supabase dashboard settings and env vars, the
frontend files on hostnext, Redis (temporary data only), and Supabase's own internal schemas (realtime, vault, extensions...,
which Supabase rebuilds).

---

## Reading the report

The end of `backup.log` looks like this:

```
==================== Backup checked: OK ====================
Folder:   D:\Backups\EducationAI\2026-12-14_210604  (75.1 MB)
Database: 5.0 MB, 252 tables, 831 students, 3354 marks
Files:    1216 files, 70.0 MB
No table lost many rows since 2026-12-14.
```

- **"Backup checked: OK"** means the dump was readable and every file was downloaded.
- **"WARNING: since <date>, these tables lost many rows"** lists every table that fell by more than 10% (and at least 5 rows)
  since the last good backup, e.g. `public.examinations_studentmark: 3354 -> 1200  -2154 rows (64%)`. Find out whether it was on
  purpose. This is how a mass delete like the term incident would show. If it wasn't, the previous backup still has the data;
  see below.
- **`D:\Backups\EducationAI\LAST_BACKUP_FAILED.txt`** appears when a run fails. It says why, and where the log is. The failed
  folder gets `_FAILED` added to its name. The next good run removes the file. **Check for this file now and then**, since the
  monthly run happens without you watching.

### Monthly checklist (2 minutes)
1. In `D:\Backups\EducationAI`: no `LAST_BACKUP_FAILED.txt`, and a folder for this month.
2. End of its `backup.log`: "Backup checked: OK", and no WARNING you can't explain.
3. Every few months: run `backup_now.bat --test-restore`, and copy the newest folder to an external drive.

---

## If something goes wrong

| Problem | Fix |
|---|---|
| `LAST_BACKUP_FAILED.txt` exists | Read the log it names, fix the cause below, then run `backup_now.bat` by hand |
| `pg_dump not found` | Install the PostgreSQL client tools (any version ≥ the server's, 17), or set `PG_BIN` to their `bin` folder |
| `pg_dump failed: ... password` / `connection` | Check `DATABASE_URL` in `backend\.env` and the internet connection; Supabase may be down |
| `N files could not be downloaded` | Usually the network. Run it again. If it keeps failing, check `SUPABASE_URL` / `SUPABASE_KEY` (the key must be the service-role key) |
| `--test-restore`: Docker errors | Start Docker Desktop and wait until it says running. Port 55432 must be free |
| `Test restore: some tables did not match` | Don't trust that backup. Keep the folder and investigate the `MISMATCH` lines in its log |
| The task didn't run on the 1st | You must be logged in. Check with `Get-ScheduledTaskInfo` (`LastRunTime`, `LastTaskResult`), or run it now with `Start-ScheduledTask` |
| D: is full | Lower `--keep`, or move the folder with `--dest` (and change the task's command too) |

---

## Getting data back after an incident

**Never restore over the live database.** It would roll back every school's work since the backup.

1. Pick the newest good backup from **before** the incident (its `backup.log` ends in OK).
2. Start a local copy of it (Docker Desktop running):
   ```powershell
   docker run -d --name eai-restore -e POSTGRES_PASSWORD=restore -p 55432:5432 pgvector/pgvector:pg17
   $env:PGPASSWORD = 'restore'
   & 'C:\Program Files\PostgreSQL\18\bin\pg_restore.exe' --no-owner --no-privileges -h 127.0.0.1 -p 55432 -U postgres -d postgres D:\Backups\EducationAI\<date>\database.dump
   ```
   About 14 messages about Supabase's own extensions (`extensions` schema, `pgcrypto`, `uuid-ossp`, `supabase_vault`,
   `pg_stat_statements`) are expected. The app tables restore fully: the first `--test-restore` (2026-12-14) matched 215 of 215.
3. Find the lost rows in the local copy:
   `& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' -h 127.0.0.1 -p 55432 -U postgres`.
   Example: one school's exams and marks for one term are `examinations_exam` (by `school_id`, `term_id`) →
   `examinations_examsubject` → `examinations_studentmark`.
4. Export just those rows, and write a small script that inserts them back into Supabase, keeping their ids. **Get approval before
   running it.** Writes to Supabase always need approval. Check first that the parent rows (term, class, students) still exist.
5. Lost files: upload them from the backup's `files\` folder back into the bucket with the same path.
6. Remove the local copy: `docker rm -f eai-restore`.

---

## Safety

- The backup holds every student's and parent's personal data, phone numbers, fee records and password hashes, in **plain
  folders** (decided 2026-12-14). Keep the PC's Windows login locked.
- It's outside the repo, so it can never be committed. **Never** copy a backup into the repo, a chat or a shared drive.
- Keep a second copy off this PC (an external drive), so one disk failure can't lose both the PC copy and the live data.
- Secrets come from `backend\.env`. They go only into environment variables and request headers, and are never written into
  the backup or the log.

## For developers

- Files: `scripts/backup/backup_supabase.py` (the work), `backup_now.bat` (wrapper), `install_schedule.ps1` (the task),
  `test_backup_supabase.py` (offline tests), `README.md`.
- Tests: `python -m pytest scripts/backup -p no:django -q`.
- It connects through Supabase's **session** pooler (the `DATABASE_URL` host, port 5432) because the app's transaction pooler
  (6543) breaks `pg_dump`. Row counts use a read-only connection. Files are listed from `storage.objects` and downloaded
  8 at a time, with 3 retries each.
- Skipped schemas are `SKIP_SCHEMAS` in the script. Counted schemas are `public`, `auth` and `storage`.
