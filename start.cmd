@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
uv run --frozen --python 3.12 python launch.py
if errorlevel 1 pause
