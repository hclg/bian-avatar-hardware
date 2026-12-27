# Foreground login supervisor. The user controls registration and secret injection.
param([string]$Config="data/hub.toml", [string]$HarnessConfig="data/harness.toml", [switch]$Personal, [switch]$KeepHarness)
$ErrorActionPreference = "Stop"
Set-Location (Resolve-Path "$PSScriptRoot/../..")
$python = (Resolve-Path ".venv/Scripts/python.exe").Path
$desktop = (Resolve-Path "dist/desktop/Bian_Desktop_V4.exe").Path
$Config = (Resolve-Path $Config).Path
if ($Personal) {
    # Re-open the same interactive session without launching a competing Hub.
    $existing = $null
    if ([Threading.EventWaitHandle]::TryOpenExisting('Local\BianNativeOpenV5', [ref]$existing)) {
        try { [void]$existing.Set() } finally { $existing.Dispose() }
        return
    }
    # Session-only token, shared with these two child processes, never a device credential.
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $env:BIAN_DESKTOP_TOKEN = [Convert]::ToBase64String($bytes)
    Remove-Item Env:BIAN_ROVER_URL -ErrorAction SilentlyContinue
}
$harnessService = $null
if ($HarnessConfig -and (Test-Path $HarnessConfig) -and (Test-Path "server/bian_harness.py")) {
    $resolvedHarness = (Resolve-Path $HarnessConfig).Path
    $harnessPort = & $python -B server/bian_harness.py $resolvedHarness --port
    if ($LASTEXITCODE -eq 0 -and $harnessPort) {
        $harnessUp = $false
        try {
            $hh = Invoke-RestMethod -Uri "http://127.0.0.1:$harnessPort/health" -TimeoutSec 1 -MaximumRedirection 0
            if ($hh.ok -eq $true) { $harnessUp = $true }
        } catch {}
        if (!$harnessUp) {
            $harnessService = Start-Process -FilePath $python -ArgumentList "-B server/bian_harness.py ""$resolvedHarness""" -WindowStyle Hidden -PassThru
            for ($j=0; $j -lt 25; $j++) {
                if ($harnessService.HasExited) { break }
                try {
                    $hh = Invoke-RestMethod -Uri "http://127.0.0.1:$harnessPort/health" -TimeoutSec 1 -MaximumRedirection 0
                    if ($hh.ok -eq $true) { break }
                } catch { Start-Sleep -Milliseconds 300 }
            }
        }
    }
}
$port = & $python -B server/bian_runtime.py $Config --hub-port
if ($LASTEXITCODE -ne 0) { throw "Check hub configuration" }
$env:BIAN_HUB_PORT = "$port"
$env:BIAN_LAUNCH_ID = [guid]::NewGuid().ToString("N")
$service = Start-Process -FilePath $python -ArgumentList "-B server/bian_runtime.py ""$Config""" -WindowStyle Hidden -PassThru
try {
    $ready = $false
    for ($i=0; $i -lt 30; $i++) {
        if ($service.HasExited) { throw "Hub exited" }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 1 -MaximumRedirection 0
            if ($health.runtime -eq "standalone" -and $health.launch -eq $env:BIAN_LAUNCH_ID -and !$service.HasExited) {
                $ready = $true
                break
            }
        } catch { Start-Sleep -Milliseconds 300 }
    }
    if (!$ready) { throw "Hub unavailable" }
    foreach ($name in @("BIAN_LINK_TOKEN", "BIAN_MEMORY_TOKEN", "BIAN_MODEL_KEY", "BIAN_LOCAL_LLM_KEY", "BIAN_ROVER_TOKEN", "BIAN_HARNESS_API_KEY", "BIAN_HARNESS_FALLBACK_KEY", "BIAN_HARNESS_LOCAL_KEY")) {
        Remove-Item "Env:$name" -ErrorAction SilentlyContinue
    }
    $ui = Start-Process -FilePath $desktop -PassThru
    $ui.WaitForExit()
} finally {
    if (!$service.HasExited) { $service.Kill() }
    if ($harnessService -and !$KeepHarness -and !$harnessService.HasExited) { $harnessService.Kill() }
}
