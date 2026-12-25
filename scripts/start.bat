@echo off
setlocal
if not exist ".venv\Scripts\python.exe" (
  echo Virtual environment missing. Run scripts\setup.ps1 first.
  exit /b 1
)
".venv\Scripts\python.exe" main.py api %*
