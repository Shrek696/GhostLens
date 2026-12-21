@echo off
setlocal
cd /d "%~dp0"
echo GhostLens Desktop - Python 3.11 x64 - 5 GB free needed
echo First installation downloads about 1600 MB of models plus Python packages.
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
set "PY=python"
where py.exe >nul 2>nul && set "PY=py -3.11"
%PY% -I desktop\setup_models.py --check || goto fail
if not exist ".venv\Scripts\python.exe" %PY% -I -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" -m pip --disable-pip-version-check install --require-hashes --only-binary=:all: -r desktop\requirements.txt || goto fail
".venv\Scripts\python.exe" desktop\setup_models.py || goto fail
echo Ready. Double-click Start-GhostLens.bat.
if not defined GHOSTLENS_TEST pause
exit /b 0
:fail
echo Setup failed. Check Python 3.11 x64, free space and connection. Retry Setup.
if not defined GHOSTLENS_TEST pause
exit /b 1
