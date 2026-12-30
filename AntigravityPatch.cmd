@echo off
setlocal
title Antigravity GPT Patch Helper v1.0.0
set "SCRIPT=%~dp0agy-patch.py"
set "PYTHONUTF8=1"
set "JSON_OUT=0"
for %%A in (%*) do if /I "%%~A"=="--json" set "JSON_OUT=1"
if not exist "%SCRIPT%" goto noscript
where python >nul 2>nul
if not errorlevel 1 goto usepython
where py >nul 2>nul
if not errorlevel 1 goto usepy
echo Python 3.12+ was not found in PATH.
set "rc=2"
goto done
:noscript
echo Missing agy-patch.py
set "rc=2"
goto done
:usepython
python -B "%SCRIPT%" %*
set "rc=%errorlevel%"
goto done
:usepy
py -3 -B "%SCRIPT%" %*
set "rc=%errorlevel%"
:done
if "%JSON_OUT%"=="0" echo Exit code: %rc%
if "%~1"=="" pause
exit /b %rc%
