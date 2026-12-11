@echo off
chcp 65001 >nul
rem 雙擊開啟編輯模式：啟動本機伺服器並用瀏覽器打開 ?edit=1（詳見 tools\serve.py）
cd /d "%~dp0"
title myMetaverse 編輯模式

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo   找不到 Python。請先安裝 Python 3：https://www.python.org/downloads/
  echo   安裝時記得勾選「Add python.exe to PATH」。
  echo.
  pause
  exit /b 1
)

python tools\serve.py --edit %*
if errorlevel 1 pause
