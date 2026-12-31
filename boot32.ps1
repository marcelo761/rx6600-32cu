# Instala, ativa ou remove a opcao de boot "Windows 32 CUs".
#   Instalar : copia o programa para a particao de boot, cria a opcao no FIM da
#              lista e a usa SO no proximo boot. O Windows normal segue padrao.
#   Padrao   : poe "Windows 32 CUs" como primeira opcao (depois de testar).
#   Normal   : volta o Windows normal para primeira opcao, sem desinstalar.
#   Remover  : apaga a opcao e o programa.
#   Atualizar: troca o programa instalado por este e poe os 32 CUs em primeiro.
#              Com -SemInicioRapido, desliga tambem a Inicializacao Rapida, para
#              que Desligar e ligar sempre passe por um boot completo.
#   Estado   : mostra a ordem de boot e o programa instalado, sem mudar nada.
# Nunca altera \EFI\Microsoft nem a entrada original do Windows.
param(
    [Parameter(Mandatory)][ValidateSet('Instalar', 'Padrao', 'Normal', 'Remover', 'Atualizar', 'Estado')][string]$Acao,
    [switch]$Simular,
    [switch]$SemInicioRapido
)
$ErrorActionPreference = 'Stop'
$nome = 'Windows 32 CUs'
$casa = Join-Path $env:ProgramData 'RX6600_32CU'      # guarda script, programa e estado
$estado = Join-Path $casa 'entrada.txt'
$pastaEfi = '\EFI\RX6600_32CU'
$arquivo = 'rx6600_32cu_auto.efi'
$guidRe = '\{[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}'

function Invoke-Bcd([string[]]$Argumentos) {
    if ($Simular) { Write-Host "  bcdedit $($Argumentos -join ' ')"; return '{11111111-2222-3333-4444-555555555555}' }
    $saida = & bcdedit.exe @Argumentos
    if ($LASTEXITCODE) { throw "bcdedit $($Argumentos -join ' ') falhou: $saida" }
    return ($saida -join "`n")
}

function Invoke-NaParticaoEfi([scriptblock]$Bloco) {
    $letra = 'S', 'T', 'U', 'V', 'W', 'X', 'Y' | Where-Object { -not (Test-Path "${_}:\") } | Select-Object -First 1
    if (-not $letra) { throw 'Sem letra livre para abrir a particao de boot.' }
    if ($Simular) { Write-Host "  mountvol ${letra}: /S  ...  /D"; return }
    & mountvol.exe "${letra}:" /S
    if ($LASTEXITCODE) { throw 'Nao consegui abrir a particao de boot.' }
    try { & $Bloco "${letra}:" } finally { & mountvol.exe "${letra}:" /D }
}

function Get-Entrada {
    if ($Simular) { return '{11111111-2222-3333-4444-555555555555}' }
    if (-not (Test-Path $estado)) { throw "'$nome' nao esta instalado." }
    $g = (Get-Content $estado -TotalCount 1).Trim()
    if ($g -notmatch "^$guidRe$") { throw 'Arquivo de estado invalido.' }
    # So mexe se a entrada ainda for a nossa.
    $lista = Invoke-Bcd @('/enum', $g)
    if ($lista -notmatch [regex]::Escape($arquivo)) { throw 'A entrada guardada nao e a do programa; nao mexi.' }
    return $g
}

if (-not $Simular) {
    $eu = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $eu.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Precisa rodar como administrador.' }
}

try {
    switch ($Acao) {
        'Instalar' {
            if (Test-Path $estado) { throw "Ja esta instalado. Use -Acao Remover antes." }
            $origem = Join-Path $PSScriptRoot $arquivo
            if (-not (Test-Path $origem)) { throw "Nao achei $arquivo ao lado do script." }
            $hash = (Get-FileHash $origem).Hash
            $sb = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State' -ErrorAction SilentlyContinue).UEFISecureBootEnabled
            if ($sb -eq 1) { throw 'O Secure Boot esta ligado e o hash ainda nao foi cadastrado.' }

            Write-Host '1) Copia de seguranca da configuracao de boot'
            if (-not $Simular) {
                New-Item -ItemType Directory -Force $casa | Out-Null
                Copy-Item $origem, $PSCommandPath $casa -Force
            }
            $null = Invoke-Bcd @('/export', (Join-Path $casa "bcd_antes_$(Get-Date -Format yyyyMMdd_HHmmss)"))

            Write-Host '2) Copia do programa para a particao de boot'
            Invoke-NaParticaoEfi {
                param($d)
                if (-not (Test-Path "$d\EFI\Microsoft\Boot\bootmgfw.efi")) { throw 'Esta particao nao e a do Windows.' }
                New-Item -ItemType Directory -Force "$d$pastaEfi" | Out-Null
                Copy-Item $origem "$d$pastaEfi\$arquivo" -Force
                if ((Get-FileHash "$d$pastaEfi\$arquivo").Hash -ne $hash) { throw 'A copia saiu diferente do original.' }
            }

            Write-Host '3) Opcao de boot nova, no fim da lista'
            $g = [regex]::Match((Invoke-Bcd @('/copy', '{bootmgr}', '/d', $nome)), $guidRe).Value
            if (-not $g) { throw 'Nao consegui criar a opcao de boot.' }
            try {
                $null = Invoke-Bcd @('/set', $g, 'path', "$pastaEfi\$arquivo")
                $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', $g, '/addlast')
                if (-not $Simular) { Set-Content $estado $g -Encoding ascii }
                Write-Host '4) Usar so no proximo boot'
                $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'bootsequence', $g)
            } catch {
                if (-not $Simular) { & bcdedit.exe /delete $g | Out-Null; Remove-Item $estado -ErrorAction SilentlyContinue }
                throw
            }
            Write-Host "`nPRONTO. Reinicie: so o proximo boot usa os 32 CUs."
        }
        'Padrao' {
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', (Get-Entrada), '/addfirst')
            Write-Host "PRONTO. '$nome' agora e a primeira opcao."
        }
        'Normal' {
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', '{bootmgr}', '/addfirst')
            Write-Host 'PRONTO. O Windows normal voltou a ser a primeira opcao.'
        }
        'Atualizar' {
            $g = Get-Entrada
            $origem = Join-Path $PSScriptRoot $arquivo
            if (-not (Test-Path $origem)) { throw "Nao achei $arquivo ao lado do script." }
            $hash = (Get-FileHash $origem).Hash
            Write-Host '1) Troca do programa na particao de boot'
            Invoke-NaParticaoEfi {
                param($d)
                $destino = "$d$pastaEfi\$arquivo"
                if (-not (Test-Path $destino)) { throw 'O programa instalado nao esta na particao de boot.' }
                Copy-Item $destino "$destino.anterior" -Force
                Copy-Item $origem $destino -Force
                if ((Get-FileHash $destino).Hash -ne $hash) {
                    Copy-Item "$destino.anterior" $destino -Force
                    throw 'A copia saiu diferente do original; devolvi o anterior.'
                }
                Remove-Item "$destino.anterior" -Force
            }
            if (-not $Simular -and $PSScriptRoot -ne $casa) { Copy-Item $origem, $PSCommandPath $casa -Force }
            Write-Host '2) 32 CUs como primeira opcao'
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', $g, '/addfirst')
            if ($SemInicioRapido) {
                Write-Host '3) Inicializacao Rapida desligada'
                if (-not $Simular) {
                    Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power' HiberbootEnabled 0 -Type DWord
                }
            }
            Write-Host "`nPRONTO. Vale a partir do proximo boot."
        }
        'Estado' {
            $g = Get-Entrada
            Write-Host "entrada: $g"
            Write-Host (Invoke-Bcd @('/enum', '{fwbootmgr}'))
            Invoke-NaParticaoEfi {
                param($d)
                Write-Host "programa: $((Get-FileHash "$d$pastaEfi\$arquivo").Hash)"
            }
        }
        'Remover' {
            $g = Get-Entrada
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', '{bootmgr}', '/addfirst')
            $null = Invoke-Bcd @('/delete', $g)
            Invoke-NaParticaoEfi {
                param($d)
                Remove-Item "$d$pastaEfi\$arquivo" -Force -ErrorAction SilentlyContinue
                Remove-Item "$d$pastaEfi" -ErrorAction SilentlyContinue
            }
            if (-not $Simular) { Remove-Item $estado }
            Write-Host 'PRONTO. A opcao e o programa foram removidos do boot.'
        }
    }
} catch {
    Write-Host "`nPAREI: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
