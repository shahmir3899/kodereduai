# Backup and restore

A monthly copy of all live data (the Supabase database and the `atten-reg` storage files) is kept on this PC in
`D:\Backups\EducationAI`. Why and how it was decided: `docs/BACKUP_PLAN.md`.

## Running it

- **Automatic:** a Windows task, "EducationAI monthly backup", runs it on the 1st of each month at 10:00. If the PC is off then,
  it runs at the next chance. It runs only while you are logged in. Set it up once:
  `powershell -ExecutionPolicy Bypass -File scripts\backup\install_schedule.ps1` (add `-Remove` to delete it).
- **By hand:** double-click `scripts\backup\backup_now.bat`, or run `python scripts\backup\backup_supabase.py`.
- **Proof it restores** (every few months): `scripts\backup\backup_now.bat --test-restore`. This needs Docker Desktop running.
  It restores into a throwaway `pgvector/pgvector:pg17` container and checks that every app table has the same number of rows.

It only reads from Supabase. Secrets come from `backend/.env` and are never written into the backup.

## What a backup holds

```
D:\Backups\EducationAI\2026-12-14\
    database.dump     pg_dump custom format: the public, auth and storage schemas (Supabase internals skipped)
    files\...         every file of the atten-reg bucket, same paths as in the bucket
    manifest.json     row count of every table, file list with sizes, dump checksum, comparison with last backup
    backup.log        what happened, and the report
```

The first backup (2026-12-14) was about 75 MB: a 5 MB dump, 1,216 files (70 MB), 252 tables, 831 students and 3,354 marks.
The last 12 good backups are kept, and older ones are deleted after a new backup passes its check.

## Checking the monthly report

- **"Backup checked: OK"** at the end of `backup.log` means the dump was readable and every file was downloaded.
- **"WARNING: ... lost many rows"** lists every table that fell by more than 10% (and at least 5 rows) since the last backup. Check
  that it was on purpose. This is how a mass delete like the 2026-12-01 term incident would show.
- **`D:\Backups\EducationAI\LAST_BACKUP_FAILED.txt`** appears when a run fails, and says where the log is. The failed folder ends in
  `_FAILED`. The next good run removes the file.

## Getting data back after an incident

**Never restore over the live database.** It would roll back every school's work since the backup.

1. Start a local copy of the backup (Docker Desktop running):
   ```powershell
   docker run -d --name eai-restore -e POSTGRES_PASSWORD=restore -p 55432:5432 pgvector/pgvector:pg17
   $env:PGPASSWORD = 'restore'
   & 'C:\Program Files\PostgreSQL\18\bin\pg_restore.exe' --no-owner --no-privileges -h 127.0.0.1 -p 55432 -U postgres -d postgres D:\Backups\EducationAI\<date>\database.dump
   ```
   About 14 messages about Supabase's own extensions (`extensions` schema, `pgcrypto`, `uuid-ossp`, `supabase_vault`,
   `pg_stat_statements`) are expected. The app tables restore fully: the first `--test-restore` (2026-12-14) matched 215 of 215.
2. Find the lost rows in the local copy with `psql` (same folder) on port 55432. For example, one school's exams and marks for one term:
   `examinations_exam` → `examinations_examsubject` → `examinations_studentmark`.
3. Export just those rows, and write a small script that inserts them back into Supabase, keeping their ids. **Get approval before
   running it.** Writes to Supabase always need approval.
4. Lost files: copy them from `files\` back into the bucket with the same path.
5. Remove the local copy: `docker rm -f eai-restore`.

## Notes

- The backup holds every student's and parent's personal data and password hashes, in plain folders (decided 2026-12-14).
  Keep the PC's login locked, and keep a second copy off this PC (an external drive) so one disk failure can't lose both.
- C: is nearly full, so backups go on D:. Use `--dest` to choose another folder.
- `PG_BIN` can point to another PostgreSQL `bin` folder. By default the newest one in `C:\Program Files\PostgreSQL` is used.
- Tests for the offline parts: `python -m pytest scripts/backup -p no:django -q`.
