# Opened by the desktop shortcut: brings what the program needs up to date and opens it with no window of its own (backend\app\desktop.py), which
# also shows the one that is already open. It is closed on its screen. With a terminal, to develop, there is start.ps1.
# Text shown here has no accents: PowerShell 5.1 reads a file without BOM as ANSI.
$ErrorActionPreference = "Stop"
$Backend = Join-Path $PSScriptRoot "backend"
$Python = Join-Path $Backend ".venv\Scripts\pythonw.exe"

try {
    # Not with the program open, as what it is using cannot be changed.
    $Port = if ($env:COTEJO_PORT) { [int]$env:COTEJO_PORT } else { 8000 }
    $Open = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | Where-Object { $_.Port -eq $Port }
    if (-not $Open) {
        if (-not (Test-Path (Join-Path $PSScriptRoot "frontend\dist\index.html"))) {
            Write-Host "Building the interface for the first time... / Montando a interface pela primeira vez..." -ForegroundColor Cyan
            Push-Location (Join-Path $PSScriptRoot "frontend")
            bun install
            if ($LASTEXITCODE -eq 0) { bun run build }
            if ($LASTEXITCODE -ne 0) { throw "bun: $LASTEXITCODE" }
            Pop-Location
        }
        uv sync --quiet --project $Backend
        if ($LASTEXITCODE -ne 0 -and -not (Test-Path $Python)) { throw "uv: $LASTEXITCODE" }
    }
    Start-Process $Python -ArgumentList "-m", "app.desktop" -WorkingDirectory $Backend
} catch {
    # In a window of its own, as that of this file may be hidden.
    $null = (New-Object -ComObject WScript.Shell).Popup("Cotejo did not open. Run start.ps1 to see why.`nO Cotejo nao abriu. Rode o start.ps1 para ver o motivo.`n`n$_", 0, "Cotejo", 16)
}
