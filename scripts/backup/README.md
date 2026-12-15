# Monthly backup of live data

Copies the live Supabase database and every storage file to `D:\Backups\EducationAI`. It only reads from Supabase.

- **Back up now:** double-click `backup_now.bat`
- **Back up and prove it restores:** `backup_now.bat --test-restore` (Docker Desktop running)
- **Automatic:** the Windows task "EducationAI monthly backup" runs on the 1st of each month at 10:00. Set it up with
  `powershell -ExecutionPolicy Bypass -File scripts\backup\install_schedule.ps1` (`-Remove` to delete).
- **Check:** the end of the newest folder's `backup.log` says "Backup checked: OK". `LAST_BACKUP_FAILED.txt` in the
  backups folder means the last run failed.
- **Tests:** `python -m pytest scripts/backup -p no:django -q`

Full guide, including how to get lost data back without overwriting live data: [docs/BACKUP_AND_RESTORE.md](../../docs/BACKUP_AND_RESTORE.md).
