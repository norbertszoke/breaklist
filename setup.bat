@echo off
REM ============================================================
REM  Break List - development environment setup (Windows)
REM  Creates .venv, installs the dependencies and writes a demo
REM  roster to the samples folder.
REM ============================================================
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    echo [1/4] .venv already exists, reusing it.
    goto install
)

echo [1/4] Creating the virtual environment (.venv)...
where py >nul 2>nul
if %errorlevel%==0 (
    py -3.14 -m venv .venv
    if errorlevel 1 py -3 -m venv .venv
) else (
    python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo ERROR: could not create .venv. Is Python 3.14 installed?
    exit /b 1
)

:install
echo [2/4] Upgrading pip...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul

echo [3/4] Installing dependencies (editable mode)...
".venv\Scripts\python.exe" -m pip install -e ".[dev]"
if errorlevel 1 (
    echo ERROR: installing the dependencies failed.
    exit /b 1
)

echo [4/4] Writing the demo roster (fictitious names)...
".venv\Scripts\python.exe" -m breaklist.devtools.demo_data

echo.
echo Done! In VS Code press F5 to start Break List.
echo From a terminal:  .venv\Scripts\python.exe -m breaklist
endlocal
