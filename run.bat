@echo off
chcp 65001 >nul
title FlowSense AI - Command Center (DevDynamos)
cd /d "%~dp0"
echo ============================================================
echo   FlowSense AI - Traffic Management ^& Accident Alert
echo   Team DevDynamos
echo ============================================================
echo.
echo [1/3] Installing Python dependencies (first run only)...
python -m pip install -r requirements.txt
echo.
echo [2/3] Checking pre-trained vision model...
python download_model.py
echo.
echo [3/3] Starting command center...
echo Open http://127.0.0.1:8000 in your browser.
echo Press Ctrl+C to stop.
echo.
python app.py
pause
