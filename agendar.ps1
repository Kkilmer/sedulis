# Agendamento da verificação semanal no Agendador de Tarefas do Windows.
#
# Uso:
#   powershell -NoProfile -ExecutionPolicy Bypass -File agendar.ps1 -Acao instalar
#   powershell -NoProfile -ExecutionPolicy Bypass -File agendar.ps1 -Acao remover
#   powershell -NoProfile -ExecutionPolicy Bypass -File agendar.ps1 -Acao status
#
# Padrão: toda segunda-feira às 08:00. Mude com -Dia (MON,TUE,...) e -Hora.

param(
    [ValidateSet('instalar', 'remover', 'status')]
    [string]$Acao = 'instalar',
    [ValidateSet('MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN')]
    [string]$Dia = 'MON',
    [string]$Hora = '08:00'
)

$ErrorActionPreference = 'Stop'
$Nome = 'CalendarioPB_VerificacaoSemanal'
$Script = Join-Path $PSScriptRoot 'verificar_semanal.py'

if (-not (Test-Path $Script)) {
    Write-Error "Script não encontrado: $Script"
    exit 1
}

function Get-Pythonw {
    # Descobre o interpretador real. O py.exe/pyw.exe em WindowsApps é só
    # um atalho da Microsoft Store e pode não funcionar dentro do Agendador.
    $real = $null
    try {
        $real = (& py.exe -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
        if ($real) { $real = "$real".Trim() }
    } catch { $real = $null }

    if ($real -and (Test-Path $real)) {
        $dir = Split-Path $real
        $pw = Join-Path $dir 'pythonw.exe'
        if (Test-Path $pw) { return $pw }
        return $real
    }

    foreach ($nome in @('pythonw.exe', 'pyw.exe', 'python.exe', 'py.exe')) {
        $cmd = Get-Command $nome -ErrorAction SilentlyContinue
        if ($cmd) { return $cmd.Source }
    }
    return $null
}

switch ($Acao) {
    'instalar' {
        $py = Get-Pythonw
        if (-not $py) {
            Write-Error "Python não encontrado no PATH (py.exe / python.exe)."
            exit 1
        }
        $tr = '"' + $py + '" "' + $Script + '"'
        $saida = & schtasks.exe /Create /TN $Nome /TR $tr /SC WEEKLY /D $Dia /ST $Hora /F 2>&1
        $codigo = $LASTEXITCODE
        Write-Output ($saida | Out-String).Trim()
        if ($codigo -ne 0) {
            Write-Error "schtasks retornou código $codigo."
            exit $codigo
        }
        Write-Output ""
        Write-Output "Tarefa '$Nome' criada: $Dia às $Hora."
    }
    'remover' {
        $saida = & schtasks.exe /Delete /TN $Nome /F 2>&1
        $codigo = $LASTEXITCODE
        Write-Output ($saida | Out-String).Trim()
        if ($codigo -ne 0) {
            Write-Error "schtasks retornou código $codigo (a tarefa existe?)."
            exit $codigo
        }
        Write-Output "Tarefa '$Nome' removida."
    }
    'status' {
        $saida = & schtasks.exe /Query /TN $Nome /FO LIST /V 2>&1
        $codigo = $LASTEXITCODE
        Write-Output ($saida | Out-String).Trim()
        if ($codigo -ne 0) { exit $codigo }
    }
}
