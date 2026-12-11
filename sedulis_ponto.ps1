<#
    sedulis_ponto.ps1
    Automacao do registro de ponto (CGE-PB / SAP) via Firefox Marionette.

    Acessa a pagina por seletor CSS real, em vez de contar TABs:
      1. #edMatricula ............. campo da matricula
      2. input[name="BtSalvar"] ... botao "Registrar o ponto"
      3. .confirm-ok .............. botao de confirmacao do modal de duplicidade
      4. .success-hero / .alert-* . verificacao do resultado

    Nao grava nenhum arquivo de estado do navegador: le a pagina e reporta.
#>
[CmdletBinding()]
param(
    [string]$Matricula         = '',
    [string]$Url               = 'https://cge.pb.gov.br/gati/sap/Sap25.asp',
    [string]$Firefox           = '',
    [string]$Perfil            = '',
    [int]   $Porta             = 2829,
    [string]$LogDir            = '',
    [int]   $EsperaConectar    = 60,
    [int]   $EsperaElemento    = 30,
    [switch]$DryRun
)

if (-not $Perfil) { $Perfil = Join-Path $PSScriptRoot 'dados\perfil_firefox' }
if (-not $LogDir) { $LogDir = Join-Path $PSScriptRoot 'dados\logs' }

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

# Sem isso o console do Windows grava em OEM(850) e os acentos saem como "?".
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $OutputEncoding = [System.Text.Encoding]::UTF8
} catch { }

# ---------------------------------------------------------------- log ------

$script:Data   = Get-Date -Format 'yyyyMMdd'
$script:LogFile = Join-Path $LogDir ("ponto_{0}.log" -f $script:Data)

if (-not (Test-Path -LiteralPath $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Write-Log {
    param([string]$Mensagem, [string]$Nivel = 'INFO')
    $linha = "[{0}] {1,-5} {2}" -f (Get-Date -Format 'HH:mm:ss'), $Nivel, $Mensagem
    Write-Host $linha
    [System.IO.File]::AppendAllText($script:LogFile, $linha + "`r`n", $Utf8NoBom)
}

# Resumo final, so no terminal, para o operador ler de relance.
function Write-Painel {
    param([string]$Titulo, [string[]]$Linhas, [string]$Cor = 'Gray')
    $separador = '=================================================='
    Write-Host ''
    Write-Host $separador -ForegroundColor $Cor
    Write-Host ("  {0}" -f $Titulo) -ForegroundColor $Cor
    foreach ($l in $Linhas) {
        if ($null -ne $l) { Write-Host ("  {0}" -f $l) -ForegroundColor $Cor }
    }
    Write-Host $separador -ForegroundColor $Cor
    Write-Host ''
}

# Verdadeiro apenas quando o .bat foi aberto por duplo clique no Explorer.
function Test-DuploClique {
    try {
        $eu    = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $PID"
        $paiId = $eu.ParentProcessId
        for ($nivel = 0; $nivel -lt 8 -and $paiId -gt 0; $nivel++) {
            $pai = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $paiId" -ErrorAction SilentlyContinue
            if (-not $pai) { break }
            if ($pai.Name -ieq 'explorer.exe') { return $true }
            if ($pai.Name -match '^(taskhost|taskeng|svchost|services)\.exe$') { return $false }
            $paiId = $pai.ParentProcessId
        }
    } catch { }
    return $false
}

function Clean-Text {
    param($Valor)
    if ($null -eq $Valor) { return '' }
    $t = [string]$Valor
    $t = $t -replace '\s+', ' '
    return $t.Trim()
}

# ------------------------------------------------------ perfis do firefox ---

function Find-Firefox {
    $candidatos = @(
        $Firefox,
        (Join-Path $env:ProgramFiles 'Mozilla Firefox\firefox.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'Mozilla Firefox\firefox.exe'),
        (Join-Path $env:LOCALAPPDATA 'Mozilla Firefox\firefox.exe')
    ) | Where-Object { $_ }
    foreach ($c in $candidatos) {
        if (Test-Path -LiteralPath $c) { return (Resolve-Path -LiteralPath $c).Path }
    }
    return $null
}

function Stop-FirefoxDoPerfil {
    param([string]$CaminhoPerfil)
    $alvo = $CaminhoPerfil.ToLower()
    $achados = Get-CimInstance -ClassName Win32_Process -Filter "Name = 'firefox.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine.ToLower().Contains($alvo) }
    foreach ($p in $achados) {
        Write-Log ("Removendo processo firefox residuo (PID {0})" -f $p.ProcessId) 'AVISO'
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    }
}

function New-Perfil {
    param([string]$CaminhoPerfil, [int]$PortaMarionette)
    if (-not (Test-Path -LiteralPath $CaminhoPerfil)) {
        New-Item -ItemType Directory -Path $CaminhoPerfil -Force | Out-Null
        Write-Log ("Perfil criado em {0}" -f $CaminhoPerfil)
    }
    $prefs = @(
        'user_pref("marionette.port", {0});' -f $PortaMarionette
        'user_pref("marionette.log.level", "Error");'
        'user_pref("marionette.navigate-after-click.enabled", true);'
        'user_pref("browser.shell.checkDefaultBrowser", false);'
        'user_pref("browser.startup.page", 0);'
        'user_pref("browser.startup.homepage", "about:blank");'
        'user_pref("browser.startup.firstrunSkipsHomepage", true);'
        'user_pref("browser.aboutwelcome.enabled", false);'
        'user_pref("browser.sessionstore.resume_from_crash", false);'
        'user_pref("browser.tabs.warnOnClose", false);'
        'user_pref("browser.warnOnQuitShortcut", false);'
        'user_pref("browser.download.useDownloadDir", true);'
        'user_pref("browser.download.folderList", 2);'
        'user_pref("browser.download.dir", "{0}");' -f $env:TEMP
        'user_pref("browser.safebrowsing.malware.enabled", false);'
        'user_pref("browser.safebrowsing.phishing.enabled", false);'
        'user_pref("browser.safebrowsing.blockedURIs.enabled", false);'
        'user_pref("app.update.auto", false);'
        'user_pref("app.update.enabled", false);'
        'user_pref("extensions.update.enabled", false);'
        'user_pref("datareporting.policy.dataSubmissionEnabled", false);'
        'user_pref("datareporting.healthreport.uploadEnabled", false);'
        'user_pref("toolkit.telemetry.enabled", false);'
        'user_pref("toolkit.telemetry.unified", false);'
        'user_pref("toolkit.telemetry.server", "");'
        'user_pref("network.captive-portal-service.enabled", false);'
        'user_pref("network.connectivity-service.enabled", false);'
        'user_pref("dom.webnotifications.enabled", false);'
        'user_pref("signon.rememberSignons", false);'
        'user_pref("privacy.trackingprotection.enabled", false);'
    )
    [System.IO.File]::WriteAllText((Join-Path $CaminhoPerfil 'user.js'), (($prefs -join "`n") + "`n"), $Utf8NoBom)
    Remove-Item -LiteralPath (Join-Path $CaminhoPerfil 'prefs.js') -Force -ErrorAction SilentlyContinue
}

# ------------------------------------------------- cliente marionette -------
# Protocolo: frame = <bytes>:<json utf8>
#   cliente -> servidor : [0, id, "WebDriver:Comando", {params}]
#   servidor -> cliente : [1, id, erro, resultado]
#   evento  -> cliente   : [0, id, "evento", {params}]  (responder [1,id,null,null])

$script:Stream   = $null
$script:Client   = $null
$script:MsgId    = 0
$script:Conectado = $false

function Read-Frame {
    $sb = New-Object System.Text.StringBuilder
    while ($true) {
        $b = $script:Stream.ReadByte()
        if ($b -lt 0) { throw 'Conexao com o Marionette encerrada (leitura do tamanho).' }
        if ($b -eq 58) { break }   # ':'
        [void]$sb.Append([char]$b)
    }
    $len = [int]$sb.ToString()
    if ($len -le 0) { throw 'Frame com tamanho invalido.' }
    $buf = New-Object byte[] $len
    $off = 0
    while ($off -lt $len) {
        $lido = $script:Stream.Read($buf, $off, $len - $off)
        if ($lido -le 0) { throw 'Conexao com o Marionette encerrada (leitura do corpo).' }
        $off += $lido
    }
    return [System.Text.Encoding]::UTF8.GetString($buf)
}

function Write-Frame {
    param($Objeto)
    # -InputObject e obrigatorio: via pipeline o PowerShell descompacta o array
    # e descarta os $null do final, corrompendo o frame.
    $json = ConvertTo-Json -InputObject $Objeto -Depth 12 -Compress
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($json)
    $lenBytes = [System.Text.Encoding]::ASCII.GetBytes(('{0}:' -f $bytes.Length))
    $script:Stream.Write($lenBytes, 0, $lenBytes.Length)
    $script:Stream.Write($bytes, 0, $bytes.Length)
    $script:Stream.Flush()
}

function Invoke-Marionette {
    param([string]$Comando, $Parametros = @{})
    if (-not $script:Conectado) { throw "Sessao Marionette nao esta ativa: $Comando" }
    $script:MsgId++
    $id = $script:MsgId
    Write-Frame @(0, $id, $Comando, $Parametros)
    while ($true) {
        $msg = ConvertFrom-Json -InputObject (Read-Frame)
        if ($msg[0] -eq 1) {
            if ($msg[1] -ne $id) { continue }
            $erro = $msg[2]
            if ($null -ne $erro) {
                throw ('{0} [{1}]' -f $erro.error, (Clean-Text $erro.message))
            }
            return $msg[3]
        }
        # evento assincrono do servidor: confirmar para nao travar o fluxo
        Write-Frame @(1, $msg[1], $null, $null)
    }
}

function Open-Marionette {
    param([int]$Porta, [int]$TimeoutSec)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    $tentativa = 0
    while ((Get-Date) -lt $deadline) {
        $tentativa++
        try {
            $c = New-Object System.Net.Sockets.TcpClient
            $c.ReceiveTimeout = 120000
            $c.SendTimeout    = 120000
            $c.Connect('127.0.0.1', $Porta)
            $script:Client = $c
            $script:Stream = $c.GetStream()
            $script:Stream.ReadTimeout  = 120000
            $script:Stream.WriteTimeout = 120000

            $handshake = ConvertFrom-Json -InputObject (Read-Frame)
            $script:Conectado = $true
            $null = Invoke-Marionette 'WebDriver:NewSession' @{ capabilities = @{ alwaysMatch = @{} } }
            return [string]$handshake.marionetteProtocol
        } catch {
            Close-Marionette
            Start-Sleep -Milliseconds 800
        }
    }
    throw ("Marionette nao respondeu na porta {0} apos {1}s." -f $Porta, $TimeoutSec)
}

function Close-Marionette {
    if ($script:Stream) { $script:Stream = $null }
    if ($script:Client) {
        try { $script:Client.Close() } catch { }
        $script:Client = $null
    }
    $script:Conectado = $false
}

function Unwrap-Value {
    # Os comandos legados do WebDriver devolvem {"value": <resultado>}.
    param($Resultado)
    if ($null -eq $Resultado) { return $null }
    if ($Resultado -is [string]) { return $Resultado }
    $props = @($Resultado.PSObject.Properties)
    if ($props.Count -eq 1 -and $props[0].Name -eq 'value') { return $props[0].Value }
    return $Resultado
}

function Get-Ref {
    param($Resultado)
    $r = Unwrap-Value $Resultado
    if ($null -eq $r -or $r -is [string]) { return $null }
    foreach ($p in $r.PSObject.Properties) {
        if ($p.Name -like 'element-*') { return $p.Value }
    }
    return $null
}

function Find-Opcional {
    param([string]$Css)
    try { return Get-Ref (Invoke-Marionette 'WebDriver:FindElement' @{ using = 'css selector'; value = $Css }) }
    catch { return $null }
}

function Wait-Elemento {
    param([string]$Css, [int]$TimeoutSec, [switch]$Opcional)
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    do {
        $ref = Find-Opcional $Css
        if ($ref) { return $ref }
        Start-Sleep -Milliseconds 400
    } while ((Get-Date) -lt $deadline)
    if ($Opcional) { return $null }
    throw ('Elemento nao apareceu em {0}s: {1}' -f $TimeoutSec, $Css)
}

function Get-ElementoTexto {
    param([string]$Ref)
    if (-not $Ref) { return '' }
    try { return Clean-Text (Unwrap-Value (Invoke-Marionette 'WebDriver:GetElementText' @{ id = $Ref })) }
    catch { return '' }
}

function Clicar {
    param([string]$Css, [string]$Descricao)
    $ref = Wait-Elemento -Css $Css -TimeoutSec $EsperaElemento
    $null = Invoke-Marionette 'WebDriver:ElementClick' @{ id = $ref }
    Write-Log ('Clicado em {0} -> "{1}"' -f $Css, $Descricao) 'OK'
}

# ------------------------------------------------------------- fluxo -------

$exitCode = 1
$proc = $null
$script:DataHoraRegistro = ''
$script:TextoConfirmacao = ''
$script:MotivoFalha = ''
$script:ModoDryRun = $false

Write-Log '=================================================='
Write-Log 'sedulis_ponto v1 (Firefox Marionette / DOM)'
Write-Log ('Iniciado em: {0}' -f (Get-Date -Format 'dd/MM/yyyy HH:mm:ss'))
Write-Log ('Matricula:  {0}' -f $Matricula)
Write-Log ('URL:       {0}' -f $Url)
Write-Log ('Log:       {0}' -f $script:LogFile)
Write-Log '=================================================='

try {
    $exe = Find-Firefox
    if (-not $exe) { throw 'Firefox nao foi encontrado.' }
    Write-Log ('Firefox: {0}' -f $exe) 'OK'

    Stop-FirefoxDoPerfil -CaminhoPerfil $Perfil
    New-Perfil -CaminhoPerfil $Perfil -PortaMarionette $Porta

    $args = @('-no-remote', '-profile', $Perfil, '--marionette', '--new-window', 'about:blank')
    $proc = Start-Process -FilePath $exe -ArgumentList $args -PassThru
    Write-Log ('Firefox iniciado (PID {0}, porta Marionette {1})' -f $proc.Id, $Porta) 'OK'

    $proto = Open-Marionette -Porta $Porta -TimeoutSec $EsperaConectar
    Write-Log ('Sessao Marionette conectada (protocolo {0})' -f $proto) 'OK'

    $null = Invoke-Marionette 'WebDriver:SetTimeouts' @{
        implicit = 5000
        pageLoad = 60000
        script   = 30000
    }

    # 1) abrir a pagina
    $null = Invoke-Marionette 'WebDriver:Navigate' @{ url = $Url }
    Write-Log ('Pagina carregada: {0}' -f $Url) 'OK'

    # 2) preencher a matricula
    $refMat = Wait-Elemento -Css '#edMatricula' -TimeoutSec $EsperaElemento
    $null = Invoke-Marionette 'WebDriver:ElementClear' @{ id = $refMat }
    $null = Invoke-Marionette 'WebDriver:ElementSendKeys' @{ id = $refMat; text = $Matricula }
    Write-Log ('Matricula "{0}" preenchida em #edMatricula' -f $Matricula) 'OK'

    # 3) ACIONAR "Registrar o ponto" (o botao correto, por seletor)
    if ($DryRun) {
        $alvos = @('input[name="BtSalvar"]', '.confirm-ok', '.success-hero', '.alert-error', '.alert-warning')
        foreach ($a in $alvos) {
            $existe = [bool](Find-Opcional $a)
            Write-Log ("[DryRun] {0,-28} presente={1}" -f $a, $existe) 'INFO'
        }
        Write-Log '[DryRun] Nenhum botao clicado. Nenhum ponto registrado.' 'AVISO'
        $script:ModoDryRun = $true
        $exitCode = 0
        return
    }

    Clicar -Css 'input[name="BtSalvar"]' -Descricao 'Registrar o ponto'

    # 4) confirmar, se o sistema exigir (duplicidade nos ultimos 5 minutos)
    $confirmacoes = 0
    while ($true) {
        $refOverlay = Wait-Elemento -Css '.confirm-overlay' -TimeoutSec 10 -Opcional
        if (-not $refOverlay) { break }
        $confirmacoes++
        if ($confirmacoes -gt 2) { throw 'Modal de confirmacao reapareceu em laco.' }
        $pergunta = Get-ElementoTexto (Find-Opcional '.confirm-question')
        $horaPrev  = Get-ElementoTexto (Find-Opcional '.confirm-time')
        Write-Log ('Modal de confirmacao detectado (previo: {0}{1})' -f $horaPrev, $(if ($pergunta) { " - $pergunta" } else { '' })) 'AVISO'
        Clicar -Css '.confirm-ok' -Descricao 'Confirmar registro'
        # sai assim que o desfecho aparecer, sem esperar o timeout do overlay
        if (Find-Opcional '.success-hero, .alert-error, .alert-warning') { break }
    }
    if ($confirmacoes -eq 0) {
        Write-Log 'Nenhuma confirmacao exigida pelo sistema.' 'INFO'
    } else {
        Write-Log ('Confirmacoes concluidas: {0}' -f $confirmacoes) 'OK'
    }

    # 5) verificar o desfecho
    $null = Wait-Elemento -Css '.success-hero, .alert-error, .alert-warning' -TimeoutSec 15 -Opcional
    Start-Sleep -Milliseconds 800

    $refSucesso = Find-Opcional '.success-hero'
    if ($refSucesso) {
        $data  = Get-ElementoTexto (Find-Opcional '.confirm-date')
        $hora  = Get-ElementoTexto (Find-Opcional '.confirm-time')
        $texto = Get-ElementoTexto (Find-Opcional '.success-content strong')
        if (-not $data)  { $data  = Get-ElementoTexto (Find-Opcional '.success-time') }
        Write-Log '.success-hero presente: ponto registrado.' 'OK'
        if ($texto) { Write-Log ("  Confirmacao: {0}" -f $texto) 'OK' }
        if ($data)  { Write-Log ("  Data/hora:   {0} {1}" -f $data, $hora) 'OK' }
        $script:DataHoraRegistro = (@($data, $hora) | Where-Object { $_ }) -join ' '
        $script:TextoConfirmacao = $texto
        $exitCode = 0
    }
    else {
        $alerta = $null
        foreach ($sel in @('.alert-error', '.alert-warning', '.alert-success')) {
            $alerta = Find-Opcional $sel
            if ($alerta) { break }
        }
        if ($alerta) {
            $msg = Get-ElementoTexto $alerta
            Write-Log ("Sistema respondeu: {0}" -f $msg) 'ERRO'
            $script:MotivoFalha = $msg
            $exitCode = 1
        }
        else {
            $temForm = [bool](Find-Opcional 'input[name="BtSalvar"]')
            $foto    = [bool](Find-Opcional '.photo-box img')
            Write-Log 'Sem confirmacao de sucesso nem alerta no retorno.' 'ERRO'
            Write-Log ("  formulario de registro visivel: {0} | foto carregada: {1}" -f $temForm, $foto) 'ERRO'
            $script:MotivoFalha = 'A pagina nao confirmou o registro.'
            $exitCode = 1
        }
    }
}
catch {
    Write-Log ("FALHA: {0}" -f $_.Exception.Message) 'ERRO'
    $script:MotivoFalha = $_.Exception.Message
    $exitCode = 1
}
finally {
    # fecha a janela do Firefox dedicado, primeiro pelo Marionette, depois por seguranca
    $fechou = $false
    try {
        if ($script:Conectado) {
            $null = Invoke-Marionette 'Marionette:Quit' @{ flags = @('eForceQuit') }
            $fechou = $true
        }
    } catch { }
    Close-Marionette

    if ($proc) {
        Start-Sleep -Milliseconds 1000
        if (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue) {
            Write-Log ("Firefox ainda ativo (PID {0}); forcando encerramento." -f $proc.Id) 'AVISO'
            try { & taskkill.exe /PID $proc.Id /T /F 2>&1 | Out-Null } catch { }
            Start-Sleep -Milliseconds 800
        }
        $fechou = -not [bool](Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)
    }
    Stop-FirefoxDoPerfil -CaminhoPerfil $Perfil

    $rotulo = if ($exitCode -eq 0) { 'SUCESSO' } else { 'FALHA' }
    Write-Log ("Navegador fechado: {0}" -f $fechou) $(if ($fechou) { 'OK' } else { 'ERRO' })
    Write-Log ("Resultado: {0} (exit {1})" -f $rotulo, $exitCode) $(if ($exitCode -eq 0) { 'OK' } else { 'ERRO' })
    Write-Log '=================================================='

    # painel final no terminal
    if ($script:ModoDryRun) {
        $linhas = @(
            ('Ponto:     {0}' -f $Matricula),
            'Situacao:  DryRun - nada foi clicado, nenhum ponto registrado',
            ('Pagina:    {0}' -f $Url),
            ('Navegador: {0}' -f $(if ($fechou) { 'fechado' } else { 'ENCERRADO COM FALHA' })),
            ('Log:       {0}' -f $script:LogFile)
        )
        Write-Painel -Titulo 'DRY RUN CONCLUIDO (SEM GRAVAR PONTO)' -Linhas $linhas -Cor 'Yellow'
    }
    elseif ($exitCode -eq 0) {
        $linhas = @(
            ('Ponto:      {0}' -f $Matricula),
            $(if ($script:DataHoraRegistro) { 'Registrado:  {0}' -f $script:DataHoraRegistro }),
            $(if ($script:TextoConfirmacao) { 'Confirmacao: {0}' -f $script:TextoConfirmacao }),
            ('Navegador:  {0}' -f $(if ($fechou) { 'fechado' } else { 'ENCERRADO COM FALHA' })),
            ('Log:        {0}' -f $script:LogFile)
        )
        Write-Painel -Titulo 'REGISTRO REALIZADO COM SUCESSO' -Linhas $linhas -Cor 'Green'
    }
    else {
        $linhas = @(
            ('Ponto:   {0}' -f $Matricula),
            ('Motivo:  {0}' -f $(if ($script:MotivoFalha) { $script:MotivoFalha } else { 'desconhecido' })),
            ('Log:     {0}' -f $script:LogFile)
        )
        Write-Painel -Titulo 'FALHA NO REGISTRO DO PONTO' -Linhas $linhas -Cor 'Red'
    }

    # Se abriu por duplo clique no Explorer, a janela do console fecharia na
    # hora. Quando vem do agendador nao ha pause algum: travaria a tarefa.
    if (Test-DuploClique) {
        Write-Host ''
        Write-Host '  Pressione ENTER para fechar esta janela...' -ForegroundColor DarkGray
        [void](Read-Host)
    }
}

exit $exitCode
