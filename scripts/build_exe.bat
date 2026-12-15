@echo off
REM Build a standalone .exe into the dist folder (flet pack = PyInstaller + Flet client).
setlocal
cd /d "%~dp0\.."
set PYTHONPATH=%CD%\src

".venv\Scripts\flet.exe" pack run_breaklist.py ^
    --name BreakList ^
    --product-name "Break List" ^
    --product-version 0.1.0 ^
    --file-description "Casino employee break list" ^
    --add-data "src\breaklist\db\migrations;breaklist\db\migrations" ^
    --hidden-import logging.config ^
    --hidden-import sqlalchemy.dialects.sqlite ^
    --pyinstaller-build-args="--collect-submodules=alembic" ^
    -y

echo.
echo The exe is here: dist\BreakList.exe
echo Its database at runtime: %%LOCALAPPDATA%%\BreakList\breaklist.db
endlocal
