[CmdletBinding()]
param(
    [switch]$RestartApp,
    [switch]$OnlyServers,
    [switch]$NoElectron,
    [int]$Port = 0,
    [string]$PythonPath = '',
    [switch]$Json,
    [switch]$Quiet
)

$ErrorActionPreference = 'Stop'
$env:MORPHEUSWIRE_LOCAL_DEV = "1"
$env:MORPHEUSWIRE_LOCAL_DEV_AUTH = "1"
$env:MORPHEUSWIRE_SERVICE_ROLE = "local"
$env:MORPHEUSWIRE_ALLOW_UNCONFIGURED_SUPABASE = "1"
$env:MORPHEUSWIRE_LOCAL_PIPELINE_EXECUTION = "1"
$repo = Split-Path -Parent $PSScriptRoot
$studioDir = Join-Path $repo 'apps\morpheus-studio'
$settingsFile = Join-Path $env:USERPROFILE '.morpheuswire\settings.json'
$logDir = Join-Path $env:USERPROFILE '.morpheuswire\logs'
if (-not (Test-Path $logDir)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
$viteLog = Join-Path $logDir 'vite_server.log'

# 1. Load settings from ~/.morpheuswire/settings.json if present
$vitePort = 5173
$sidecarPort = 8002
$sidecarEnabled = $false
$pythonExe = Join-Path $repo '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) {
    $pythonExe = 'python'
}

if (Test-Path -LiteralPath $settingsFile) {
    try {
        $cfg = Get-Content -LiteralPath $settingsFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ($cfg.servers.vitePort) { $vitePort = [int]$cfg.servers.vitePort }
        if ($cfg.servers.sidecarPort) { $sidecarPort = [int]$cfg.servers.sidecarPort }
        if ($cfg.servers.sidecarEnabled) { $sidecarEnabled = [bool]$cfg.servers.sidecarEnabled }
        if ($cfg.servers.pythonPath -and $cfg.servers.pythonPath -ne 'auto') {
            $pythonExe = $cfg.servers.pythonPath
        }
    } catch {
        if (-not $Quiet) { Write-Warning "Could not parse settings.json; using defaults" }
    }
}

if ($Port -gt 0) { $vitePort = $Port }
if ($PythonPath) { $pythonExe = $PythonPath }

if (-not $Quiet -and -not $Json) {
    Write-Host "==================================================" -ForegroundColor Cyan
    Write-Host "   Morpheus Studio - Local Server Relauncher      " -ForegroundColor Cyan
    Write-Host "==================================================" -ForegroundColor Cyan
    Write-Host " [Settings] $settingsFile"
    Write-Host " [Target]   Vite Server Port: $vitePort"
    if ($sidecarEnabled) {
        Write-Host " [Target]   Sidecar Port:     $sidecarPort"
    }
}

# 2. Function to stop any process holding a specific TCP port
function Stop-PortListener([int]$targetPort) {
    try {
        $conns = Get-NetTCPConnection -LocalPort $targetPort -State Listen -ErrorAction SilentlyContinue
        if ($conns) {
            foreach ($c in $conns) {
                $pidToKill = $c.OwningProcess
                if ($pidToKill -and $pidToKill -gt 4) {
                    if (-not $Quiet -and -not $Json) {
                        Write-Host " [-] Stopping stale listener on :$targetPort (PID $pidToKill)..." -ForegroundColor Yellow
                    }
                    taskkill /PID $pidToKill /T /F 2>$null | Out-Null
                }
            }
        }
    } catch {
        # Fallback via netstat
        $lines = netstat -ano | Select-String ":$targetPort\s+.*LISTENING"
        foreach ($l in $lines) {
            $parts = ($l.Line -split '\s+') | Where-Object { $_ -ne '' }
            $procId = $parts[-1]
            if ($procId -match '^\d+$' -and [int]$procId -gt 4) {
                taskkill /PID $procId /T /F 2>$null | Out-Null
            }
        }
    }

    # Ensure port is released
    $waitDead = [System.Diagnostics.Stopwatch]::StartNew()
    while ($waitDead.ElapsedMilliseconds -lt 3000) {
        $alive = netstat -ano | Select-String ":$targetPort\s+.*LISTENING"
        if (-not $alive) { break }
        Start-Sleep -Milliseconds 200
    }
}

# Stop old servers
Stop-PortListener $vitePort
if ($sidecarEnabled) {
    Stop-PortListener $sidecarPort
}

# 3. If full app restart was requested, optionally stop existing electron
if ($RestartApp) {
    Get-Process -Name 'electron' -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -like "*morpheus*" -or $_.CommandLine -like "*main.cjs*"
    } | Stop-Process -Force -ErrorAction SilentlyContinue
}

Start-Sleep -Milliseconds 600

# 4. Launch Vite server
if (-not $Quiet -and -not $Json) {
    Write-Host " [+] Launching Vite dev server on :$vitePort..." -ForegroundColor Green
}

$env:STUDIO_PORT = [string]$vitePort
$cimVite = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine = "cmd.exe /c npm run dev:web"
    CurrentDirectory = $studioDir
}
$vitePid = if ($cimVite -and $cimVite.ReturnValue -eq 0) { $cimVite.ProcessId } else { $null }

# 5. Launch sidecar if enabled
$sidecarPid = $null
if ($sidecarEnabled) {
    if (-not $Quiet -and -not $Json) {
        Write-Host " [+] Launching Python sidecar on :$sidecarPort..." -ForegroundColor Green
    }
    $cimSidecar = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
        CommandLine = "`"$pythonExe`" -m uvicorn web.sidecar_app:app --host 127.0.0.1 --port $sidecarPort"
        CurrentDirectory = $repo
    }
    $sidecarPid = if ($cimSidecar -and $cimSidecar.ReturnValue -eq 0) { $cimSidecar.ProcessId } else { $null }
}

# 6. Wait for Vite server port to become active (up to 15 seconds)
$ready = $false
$sw = [System.Diagnostics.Stopwatch]::StartNew()
while ($sw.ElapsedMilliseconds -lt 15000) {
    $listening = netstat -ano | Select-String ":$vitePort\s+.*LISTENING"
    if ($listening) {
        $ready = $true
        break
    }
    Start-Sleep -Milliseconds 400
}

# 7. Check result
$result = [PSCustomObject]@{
    ok = $ready
    vitePort = $vitePort
    viteUrl = "http://localhost:$vitePort"
    vitePid = $vitePid
    sidecarEnabled = $sidecarEnabled
    sidecarPort = if ($sidecarEnabled) { $sidecarPort } else { $null }
    sidecarPid = $sidecarPid
    settingsPath = $settingsFile
}

if ($ready) {
    if (-not $Quiet -and -not $Json) {
        Write-Host " [+] Vite dev server is UP: $($result.viteUrl)" -ForegroundColor Green
        if ($sidecarEnabled) {
            Write-Host " [+] Sidecar is configured on port $sidecarPort" -ForegroundColor Green
        }
    }
} else {
    if (-not $Quiet -and -not $Json) {
        Write-Host " [!] Warning: Vite dev server did not respond within 15 seconds. Check $viteLog" -ForegroundColor Red
    }
}

# 8. Launch Electron if requested
if (($RestartApp -or (-not $OnlyServers -and -not $NoElectron)) -and $ready) {
    if (-not $Quiet -and -not $Json) {
        Write-Host " [+] Launching Electron window..." -ForegroundColor Cyan
    }
    $env:VITE_DEV_SERVER_URL = $result.viteUrl
    Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c npm run dev:electron" `
        -WorkingDirectory $studioDir `
        -WindowStyle Normal
}

if ($Json) {
    $result | ConvertTo-Json -Compress
}
exit $(if ($ready) { 0 } else { 1 })
