@echo off
REM Usage: scripts\new_migration.bat "add column to employees"
REM Run it after changing models.py, then review the generated file.
setlocal
cd /d "%~dp0\.."
if "%~1"=="" (
    echo Give a description, e.g.: scripts\new_migration.bat "add column"
    exit /b 1
)
".venv\Scripts\python.exe" -m alembic upgrade head
".venv\Scripts\python.exe" -m alembic revision --autogenerate -m "%~1"
endlocal
