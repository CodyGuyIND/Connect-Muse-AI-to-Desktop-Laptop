@echo off
REM Muse AI PC Agent - pehli baar setup + start (Windows)
REM Double-click karo. Python 3 pehle se install hona chahiye (python.org, "Add to PATH" tick karke).
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python nahi mila. https://www.python.org/downloads/ se Python 3 install karo,
  echo         install karte time "Add python.exe to PATH" wala tick zaroor lagana.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Pehli baar setup ho raha hai, 1-2 minute lagega...
  python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
)

echo Agent start ho raha hai. Band karne ke liye window me bada STOP dabao ya window band kar do.
".venv\Scripts\python.exe" agent.py
pause
