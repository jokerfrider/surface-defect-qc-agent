@echo off
chcp 65001 >nul
cd /d "%~dp0"
title QC Agent Server
set "PYTHONIOENCODING=utf-8"
set "PYTHONUTF8=1"
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=C:\Users\zhouw\AppData\Local\Python\pythoncore-3.14-64\python.exe"
if not exist "%PY%" (
  echo [ERROR] Python runtime not found.
  echo Install dependencies from requirements.txt in a Python 3.14 environment.
  pause
  exit /b 1
)
"%PY%" scripts\start_web.py
if errorlevel 1 pause
