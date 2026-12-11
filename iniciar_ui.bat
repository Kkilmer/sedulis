@echo off
setlocal
set "DIR=%~dp0"
cd /d "%DIR%"
where py >nul 2>&1
if not errorlevel 1 (
  py "%DIR%ui_server.py"
  exit /b
)
where python >nul 2>&1
if not errorlevel 1 (
  python "%DIR%ui_server.py"
  exit /b
)
echo [ERRO] Python nao encontrado.
pause
