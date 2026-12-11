@echo off
chcp 65001 >nul
cd /d "%~dp0"
py "%~dp0verificar_semanal.py" %*
echo.
pause
