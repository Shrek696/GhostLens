@echo off
setlocal
cd /d "%~dp0"
set "PYTHONNOUSERSITE=1"
set "PYTHONPATH="
if not exist ".venv\Scripts\python.exe" goto fail
".venv\Scripts\python.exe" desktop\server.py
if errorlevel 1 goto fail
exit /b 0
:fail
echo GhostLens could not start. Run Setup-GhostLens.bat first.
if not defined GHOSTLENS_TEST pause
exit /b 1
