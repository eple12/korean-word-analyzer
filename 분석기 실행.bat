@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist analyzer\stdict.db python analyzer\build_db.py
python analyzer\analyze.py
pause
