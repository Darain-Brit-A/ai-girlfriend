@echo off
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv is not installed. Run:  winget install astral-sh.uv
  pause
  exit /b 1
)
rem keep Python inside this folder
set "UV_PYTHON_INSTALL_DIR=%~dp0.python"
uv run --no-dev python -m companion
if errorlevel 1 pause
