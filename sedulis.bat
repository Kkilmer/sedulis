@echo off
setlocal EnableDelayedExpansion

REM Console em UTF-8 para os acentos aparecerem certos no terminal.
chcp 65001 >nul 2>&1

REM ================================================================
REM  sedulis.bat  (wrapper calendario_pb)
REM
REM  Le configuracao de config.json e chama sedulis_ponto.ps1.
REM  Configure matricula/URL pelo painel (painel.py / UI web).
REM ================================================================

set "DIR=%~dp0"
set "SCRIPT=%DIR%sedulis_ponto.ps1"
set "CONFIG=%DIR%config.json"

if not exist "%SCRIPT%" (
    echo [ERRO] sedulis_ponto.ps1 nao foi encontrado em "%SCRIPT%".
    exit /b 1
)
if not exist "%CONFIG%" (
    echo [ERRO] config.json nao foi encontrado em "%CONFIG%".
    exit /b 1
)

where powershell.exe >nul 2>&1
if errorlevel 1 (
    echo [ERRO] powershell.exe nao encontrado no PATH.
    exit /b 1
)

REM Le config.json
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$c=Get-Content -Raw -LiteralPath '%CONFIG%' | ConvertFrom-Json; $c.ponto.matricula"`) do set "MATRICULA=%%A"
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$c=Get-Content -Raw -LiteralPath '%CONFIG%' | ConvertFrom-Json; $c.ponto.url"`) do set "URL=%%A"
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$c=Get-Content -Raw -LiteralPath '%CONFIG%' | ConvertFrom-Json; $c.ponto.log_dir"`) do set "LOG_DIR=%%A"
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$c=Get-Content -Raw -LiteralPath '%CONFIG%' | ConvertFrom-Json; $c.ponto.perfil"`) do set "PERFIL=%%A"
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$c=Get-Content -Raw -LiteralPath '%CONFIG%' | ConvertFrom-Json; $p=$c.ponto.porta_marionette; if($p){$p}else{2829}"`) do set "PORTA=%%A"
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$c=Get-Content -Raw -LiteralPath '%CONFIG%' | ConvertFrom-Json; $c.ponto.firefox"`) do set "FIREFOX=%%A"
for /f "usebackq delims=" %%A in (`powershell -NoProfile -Command "$c=Get-Content -Raw -LiteralPath '%CONFIG%' | ConvertFrom-Json; if($c.ponto.dry_run){'1'}else{'0'}"`) do set "DRYRUN=%%A"

if not defined MATRICULA set "MATRICULA="
if not defined URL set "URL=https://cge.pb.gov.br/gati/sap/Sap25.asp"
if not defined LOG_DIR set "LOG_DIR=%~dp0dados\logs"
if not defined PERFIL set "PERFIL=%~dp0dados\perfil_firefox"
if not defined PORTA set "PORTA=2829"

REM impede execucoes sobrepostas (o agendador pode disparar em cima da anterior)
set "LOCK=%TEMP%\sedulis_ponto.lock"
2>nul >"%LOCK%" ( echo %RANDOM%%RANDOM% )
if errorlevel 1 (
    echo [AVISO] Ja existe uma execucao em andamento. Encerrando.
    exit /b 0
)

set "PS_ARGS=-NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%" -Matricula "%MATRICULA%" -Url "%URL%" -LogDir "%LOG_DIR%" -Perfil "%PERFIL%" -Porta %PORTA%"
if defined FIREFOX if not "%FIREFOX%"=="" set "PS_ARGS=%PS_ARGS% -Firefox "%FIREFOX%""
if "%DRYRUN%"=="1" set "PS_ARGS=%PS_ARGS% -DryRun"

powershell.exe %PS_ARGS%

set "ERRO=%ERRORLEVEL%"
del /f /q "%LOCK%" >nul 2>&1

if not "%ERRO%"=="0" (
    echo [FALHA] Registro de ponto nao concluido. Verifique o log em "%LOG_DIR%".
) else (
    echo [OK] Registro de ponto concluido.
)

endlocal & exit /b %ERRO%
