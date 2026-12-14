@echo off
REM Monthly backup of the live Supabase data to D:\Backups\EducationAI (docs\BACKUP_AND_RESTORE.md).
REM Double-click to run. Add --test-restore to also prove the copy restores (needs Docker Desktop running).
cd /d "%~dp0..\.."
python scripts\backup\backup_supabase.py %*
set RESULT=%ERRORLEVEL%
REM Keep the window open when double-clicked, but not when the monthly task runs it.
if /i not "%~1"=="--scheduled" if /i not "%~2"=="--scheduled" pause
exit /b %RESULT%
