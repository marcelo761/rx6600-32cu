# Installs, enables or removes the "Windows 32 CUs" boot option.
#   Install : copies the program to the boot partition, creates the option at the END of
#             the list and uses it for the next boot ONLY. Normal Windows stays default.
#   Default : makes "Windows 32 CUs" the first option (after testing it).
#   Normal  : makes normal Windows the first option again, without uninstalling.
#   Update  : replaces the installed program with this one and puts the 32 CUs first.
#             With -NoFastStartup it also turns off Fast Startup, so that shutting down
#             and powering on always goes through a full boot.
#   Status  : shows the boot order and the installed program, without changing anything.
#   Remove  : deletes the option and the program.
# It never changes \EFI\Microsoft or the original Windows boot entry.
param(
    [Parameter(Mandatory)][ValidateSet('Install', 'Default', 'Normal', 'Update', 'Status', 'Remove')][string]$Action,
    [switch]$DryRun,
    [switch]$NoFastStartup
)
$ErrorActionPreference = 'Stop'
$title = 'Windows 32 CUs'
$homeDir = Join-Path $env:ProgramData 'RX6600_32CU'   # keeps the script, program and state
$stateFile = Join-Path $homeDir 'entry.txt'
$efiDir = '\EFI\RX6600_32CU'
$program = 'rx6600_32cu_auto.efi'
$guidRe = '\{[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}'
$fakeGuid = '{11111111-2222-3333-4444-555555555555}'

function Invoke-Bcd([string[]]$Arguments) {
    if ($DryRun) { Write-Host "  bcdedit $($Arguments -join ' ')"; return $fakeGuid }
    $output = & bcdedit.exe @Arguments
    if ($LASTEXITCODE) { throw "bcdedit $($Arguments -join ' ') failed: $output" }
    return ($output -join "`n")
}

function Invoke-OnEfiPartition([scriptblock]$Block) {
    $letter = 'S', 'T', 'U', 'V', 'W', 'X', 'Y' | Where-Object { -not (Test-Path "${_}:\") } | Select-Object -First 1
    if (-not $letter) { throw 'No free drive letter to open the boot partition.' }
    if ($DryRun) { Write-Host "  mountvol ${letter}: /S  ...  /D"; return }
    & mountvol.exe "${letter}:" /S
    if ($LASTEXITCODE) { throw 'Could not open the boot partition.' }
    try { & $Block "${letter}:" } finally { & mountvol.exe "${letter}:" /D }
}

function Get-Entry {
    if ($DryRun) { return $fakeGuid }
    if (-not (Test-Path $stateFile)) { throw "'$title' is not installed." }
    $g = (Get-Content $stateFile -TotalCount 1).Trim()
    if ($g -notmatch "^$guidRe$") { throw 'Invalid state file.' }
    # Only touch the entry if it is still ours.
    $list = Invoke-Bcd @('/enum', $g)
    if ($list -notmatch [regex]::Escape($program)) { throw 'The saved entry does not belong to this program; nothing was changed.' }
    return $g
}

function Get-Source {
    $source = Join-Path $PSScriptRoot $program
    if (-not (Test-Path $source)) { throw "$program was not found next to the script." }
    return $source
}

if (-not $DryRun) {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run this as administrator.' }
}

try {
    switch ($Action) {
        'Install' {
            if (Test-Path $stateFile) { throw 'Already installed. Use -Action Remove first.' }
            $source = Get-Source
            $hash = (Get-FileHash $source).Hash
            $sb = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State' -ErrorAction SilentlyContinue).UEFISecureBootEnabled
            if ($sb -eq 1) { throw 'Secure Boot is on. Turn it off before installing.' }

            Write-Host '1) Backup of the boot configuration'
            if (-not $DryRun) {
                New-Item -ItemType Directory -Force $homeDir | Out-Null
                Copy-Item $source, $PSCommandPath $homeDir -Force
            }
            $null = Invoke-Bcd @('/export', (Join-Path $homeDir "bcd_before_$(Get-Date -Format yyyyMMdd_HHmmss)"))

            Write-Host '2) Copy of the program to the boot partition'
            Invoke-OnEfiPartition {
                param($d)
                if (-not (Test-Path "$d\EFI\Microsoft\Boot\bootmgfw.efi")) { throw 'This is not the Windows boot partition.' }
                New-Item -ItemType Directory -Force "$d$efiDir" | Out-Null
                Copy-Item $source "$d$efiDir\$program" -Force
                if ((Get-FileHash "$d$efiDir\$program").Hash -ne $hash) { throw 'The copy does not match the original.' }
            }

            Write-Host '3) New boot option, at the end of the list'
            $g = [regex]::Match((Invoke-Bcd @('/copy', '{bootmgr}', '/d', $title)), $guidRe).Value
            if (-not $g) { throw 'Could not create the boot option.' }
            try {
                $null = Invoke-Bcd @('/set', $g, 'path', "$efiDir\$program")
                $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', $g, '/addlast')
                if (-not $DryRun) { Set-Content $stateFile $g -Encoding ascii }
                Write-Host '4) Use it for the next boot only'
                $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'bootsequence', $g)
            } catch {
                if (-not $DryRun) { & bcdedit.exe /delete $g | Out-Null; Remove-Item $stateFile -ErrorAction SilentlyContinue }
                throw
            }
            Write-Host "`nDONE. Restart: only the next boot uses the 32 CUs."
        }
        'Default' {
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', (Get-Entry), '/addfirst')
            Write-Host "DONE. '$title' is now the first option."
        }
        'Normal' {
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', '{bootmgr}', '/addfirst')
            Write-Host 'DONE. Normal Windows is the first option again.'
        }
        'Update' {
            $g = Get-Entry
            $source = Get-Source
            $hash = (Get-FileHash $source).Hash
            Write-Host '1) Replacing the program on the boot partition'
            Invoke-OnEfiPartition {
                param($d)
                $target = "$d$efiDir\$program"
                if (-not (Test-Path $target)) { throw 'The installed program is not on the boot partition.' }
                Copy-Item $target "$target.previous" -Force
                Copy-Item $source $target -Force
                if ((Get-FileHash $target).Hash -ne $hash) {
                    Copy-Item "$target.previous" $target -Force
                    throw 'The copy does not match the original; the previous program was put back.'
                }
                Remove-Item "$target.previous" -Force
            }
            if (-not $DryRun -and $PSScriptRoot -ne $homeDir) { Copy-Item $source, $PSCommandPath $homeDir -Force }
            Write-Host '2) 32 CUs as the first option'
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', $g, '/addfirst')
            if ($NoFastStartup) {
                Write-Host '3) Fast Startup turned off'
                if (-not $DryRun) {
                    Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power' HiberbootEnabled 0 -Type DWord
                }
            }
            Write-Host "`nDONE. It takes effect on the next boot."
        }
        'Status' {
            $g = Get-Entry
            Write-Host "entry: $g"
            Write-Host (Invoke-Bcd @('/enum', '{fwbootmgr}'))
            Invoke-OnEfiPartition {
                param($d)
                Write-Host "program: $((Get-FileHash "$d$efiDir\$program").Hash)"
            }
        }
        'Remove' {
            $g = Get-Entry
            $null = Invoke-Bcd @('/set', '{fwbootmgr}', 'displayorder', '{bootmgr}', '/addfirst')
            $null = Invoke-Bcd @('/delete', $g)
            Invoke-OnEfiPartition {
                param($d)
                Remove-Item "$d$efiDir\$program" -Force -ErrorAction SilentlyContinue
                Remove-Item "$d$efiDir" -ErrorAction SilentlyContinue
            }
            if (-not $DryRun) { Remove-Item $stateFile }
            Write-Host 'DONE. The option and the program were removed from the boot.'
        }
    }
} catch {
    Write-Host "`nSTOPPED: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
