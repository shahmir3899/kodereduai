@echo off
REM Sends new and changed guide videos to the live video host (docs\GUIDE_VIDEO_HOSTING.md).
REM Double-click: it shows the list first and asks before uploading.
cd /d "%~dp0..\.."
python scripts\videos\upload_videos.py %*
set RESULT=%ERRORLEVEL%
pause
exit /b %RESULT%
