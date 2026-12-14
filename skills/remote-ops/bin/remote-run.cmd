@echo off
setlocal
set "RR=%~dp0remote-run"
where python >nul 2>nul
if errorlevel 1 goto try_py
python "%RR%" %*
exit /b %ERRORLEVEL%
:try_py
where py >nul 2>nul
if errorlevel 1 goto no_py
py -3 "%RR%" %*
exit /b %ERRORLEVEL%
:no_py
echo remote-run: python not found 1>&2
exit /b 2
