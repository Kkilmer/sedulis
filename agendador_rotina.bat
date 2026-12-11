@echo off
setlocal
REM Wrapper: delega para o agendador Python do calendario_pb
set "DIR=%~dp0"
where py >nul 2>&1
if not errorlevel 1 (
  py "%DIR%rotina.py" agendar-hoje %*
  exit /b %ERRORLEVEL%
)
where python >nul 2>&1
if not errorlevel 1 (
  python "%DIR%rotina.py" agendar-hoje %*
  exit /b %ERRORLEVEL%
)
echo [ERRO] Python nao encontrado.
exit /b 1
