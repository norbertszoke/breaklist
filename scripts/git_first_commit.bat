@echo off
REM Initialise the git repository and make the first commit. Then push to GitHub:
REM   gh repo create casino-breaklist --private --source . --push
REM or, with a PRIVATE repo created on the GitHub website:
REM   git remote add origin https://github.com/YOUR-USER/casino-breaklist.git
REM   git push -u origin main
setlocal
cd /d "%~dp0\.."
echo Formatting and linting (Ruff)...
".venv\Scripts\ruff.exe" format .
".venv\Scripts\ruff.exe" check . --fix
echo Running the tests...
".venv\Scripts\python.exe" -m pytest
if errorlevel 1 (
    echo Some tests failed - commit skipped.
    exit /b 1
)
git init -b main
git add .
git status --short
git commit -m "Initial project: database, roster import, coloring, Flet UI"
endlocal
