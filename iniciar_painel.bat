@echo off
chcp 65001 >nul
cd /d "%~dp0"
where pyw >nul 2>&1
if %errorlevel%==0 (
    start "" pyw "%~dp0painel.py"
) else (
    start "" py "%~dp0painel.py"
)
