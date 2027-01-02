<#
Installs, uses, updates and uninstalls Cotejo, as somebody would, and stops at the first thing that is not right.

Only for a computer to be thrown away: that of GitHub or the Windows Sandbox. It installs for real and begins with no library.
    powershell -ExecutionPolicy Bypass -File prove.ps1 -Setup Cotejo-Setup-1.1.0.exe -Newer Cotejo-Setup-1.1.1.exe -Book livro.pdf
-Newer is the same folder with a later number, which the program also takes from a GitHub of this computer (`github.py`, beside this file), and -Book the `book()` of backend/tests/files.py, which has ten citations.
#>
param(
    [Parameter(Mandatory)][string]$Setup,
    [Parameter(Mandatory)][string]$Newer,
    [Parameter(Mandatory)][string]$Book,
    [string]$Logs = $env:TEMP
)
$ErrorActionPreference = "Stop"

$app = "$env:LOCALAPPDATA\Programs\Cotejo"
$data = "$env:LOCALAPPDATA\Cotejo"
$entry = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{7B0E5C52-5C0F-4B0B-9A83-6E1D3A6C4F21}_is1"
$shortcut = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Cotejo.lnk"
$site = "http://127.0.0.1:8000"

if ((Test-Path $app) -or (Test-Path $data)) { throw "There is a Cotejo here already: this is only for a computer to be thrown away" }

# Nothing of somebody is asked, as in every copy to try things. The library is where it would be without the first of them, which is seen apart.
$env:COTEJO_DATA_DIR = $data
$env:COTEJO_ZOTERO_URL = "http://127.0.0.1:9"
$env:COTEJO_KOOFR_URL = "http://127.0.0.1:9"
$env:COTEJO_DEEPL_URL = "http://127.0.0.1:9"
$env:COTEJO_AI_URL = "http://127.0.0.1:9"
$env:COTEJO_OPENALEX_URL = "http://127.0.0.1:9"
$env:COTEJO_UPDATES_URL = "http://127.0.0.1:8099"
$env:COTEJO_OBSIDIAN_DIR = "$env:TEMP\invented vault"
$env:COTEJO_TESSERACT = "none"

function Check([string]$What, [bool]$Right) {
    if (-not $Right) { throw "NOT RIGHT: $What" }
    Write-Host "ok  $What"
}
function Invoke-Setup([string]$File, [string]$Log, [string[]]$More = @()) {
    $p = Start-Process $File -ArgumentList (@("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/LOG=`"$Logs\$Log`"") + $More) -PassThru -Wait
    return $p.ExitCode
}
function Get-Ours { @(Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($app, "OrdinalIgnoreCase") }) }
function Open-Cotejo {
    $begun = Get-Date
    Start-Process $shortcut
    while ($true) {
        try { $said = Invoke-RestMethod "$site/api/program" -TimeoutSec 3; break } catch { Start-Sleep -Milliseconds 200 }
        if (((Get-Date) - $begun).TotalSeconds -gt 90) { throw "NOT RIGHT: it did not open" }
    }
    Write-Host ("    open in {0:n1} s" -f ((Get-Date) - $begun).TotalSeconds)
    return $said
}
function Send-Update([string]$What) {
    return Invoke-RestMethod "$site/api/program/update/$What" -Method Post -Headers @{ Origin = $site } -ContentType "application/json" -Body "{}"
}
function Get-Brought {
    Send-Update "download" | Out-Null
    do { Start-Sleep -Milliseconds 200; $said = Invoke-RestMethod "$site/api/program/update" } while ($said.state -eq "downloading")
    return $said
}
function Get-Openings { @(Select-String -Path "$data\logs\cotejo.log" -Pattern "open at port").Count }
function Close-Cotejo {
    $p = Start-Process "$app\python\pythonw.exe" -ArgumentList "-E -s -m app.desktop --encerrar" -WorkingDirectory "$app\backend" -PassThru -Wait
    return $p.ExitCode
}
function Wait-NoneOfOurs {
    for ($n = 0; $n -lt 50 -and (Get-Ours).Count; $n++) { Start-Sleep -Milliseconds 200 }
    return (Get-Ours).Count -eq 0
}

# A folder with something of somebody else is left as it is.
$theirs = "$env:TEMP\of somebody"
New-Item -ItemType Directory -Force "$theirs\backend" | Out-Null
Set-Content "$theirs\backend\mine.txt" "mine"
Check "a folder that is not a Cotejo is refused" ((Invoke-Setup $Setup "refused.log" "/DIR=`"$theirs`"") -ne 0)
Check "and nothing in it was deleted" (Test-Path "$theirs\backend\mine.txt")

Check "it installs, with no administrator" ((Invoke-Setup $Setup "install.log" "/LANG=pt") -eq 0)
Check "the shortcut is in the Start menu" (Test-Path $shortcut)
Check "none on the Desktop, which was not asked" (-not (Test-Path "$([Environment]::GetFolderPath('Desktop'))\Cotejo.lnk"))

$env:COTEJO_DATA_DIR = $null
Push-Location "$app\backend"
$where = & "$app\python\python.exe" -E -s -c "from app import system; from pathlib import Path; print(system.data_folder(Path.cwd().parent))"
Pop-Location
$env:COTEJO_DATA_DIR = $data
Check "the library is apart from the program: $where" ($where -eq $data)

$said = Open-Cotejo
Check "it is the one installed, version $($said.version)" ($said.version -eq (Get-Content "$app\instalado") -and $said.folder -eq $data -and $said.closable)
Check "the page opens" ((Invoke-WebRequest "$site/" -UseBasicParsing).Content -match "<div id=`"root`"")
$sent = & curl.exe -s -H "Origin: $site" -F "file=@$Book;type=application/pdf" -F "title=Os maestros do palco" -F "authors=Ana Prado" -F "year=1998" "$site/api/ingest/pdf" | ConvertFrom-Json
Check "it takes a PDF" ([bool]$sent)
for ($n = 0; $n -lt 100; $n++) {
    $full = Invoke-RestMethod "$site/api/works/1"  # the first of an empty library
    if ($full.citations.Count -ge 10) { break }
    Start-Sleep -Milliseconds 200
}
Check "and finds its citations: $($full.citations.Count)" ($full.citations.Count -eq 10)
$image = Invoke-WebRequest "$site/api/documents/$($full.documents[0].id)/pages/1/image?width=900" -UseBasicParsing
Check "a page is drawn: $($image.RawContentLength) bytes" ($image.RawContentLength -gt 5000)

# The program finds a new version and installs it, as with the button on its screen. The Python of the fake GitHub is a copy, as that of the program is taken out.
$fake = "$env:TEMP\github"
New-Item -ItemType Directory -Force $fake | Out-Null
Copy-Item $Newer $fake
robocopy "$app\python" "$env:TEMP\python" /E /XD site-packages /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { throw "The Python of the fake GitHub was not copied" }
$global:LASTEXITCODE = 0  # it gives 1 when it copies, and GitHub takes the last number of a program for that of the whole step
$number = (Get-Item $Newer).BaseName -replace "^Cotejo-Setup-"
$server = Start-Process "$env:TEMP\python\python.exe" -ArgumentList "-E -s `"$PSScriptRoot\github.py`" `"$fake`" $number 8099" -WindowStyle Hidden -PassThru
for ($n = 0; $n -lt 50; $n++) { try { Invoke-RestMethod "$env:COTEJO_UPDATES_URL/repos/gsteiners/cotejo/releases/latest" | Out-Null; break } catch { Start-Sleep -Milliseconds 200 } }
$said = Send-Update "look"
Check "it finds the new version: $($said.version)" ($said.version -eq $number -and $said.able)
New-Item "$fake\wrong" -ItemType File | Out-Null
$said = Get-Brought
Check "a file that is not the published one is refused" ($said.state -eq "" -and $said.problem)
Check "and deleted" (-not (Get-ChildItem "$data\atualizacao"))
Remove-Item "$fake\wrong"
Check "the right one comes" ((Get-Brought).state -eq "ready")
$opened = Get-Openings
$begun = Get-Date
Check "it begins to be installed" ((Send-Update "install").state -eq "installing")
while ((Get-Openings) -le $opened) {
    if (((Get-Date) - $begun).TotalSeconds -gt 300) { Get-Content "$data\atualizacao\instalacao.log" -Tail 40; throw "NOT RIGHT: it did not open again" }
    Start-Sleep -Milliseconds 300
}
Write-Host ("    updated and open in {0:n1} s" -f ((Get-Date) - $begun).TotalSeconds)
Check "it was installed, and opened again by itself" ((Get-ItemProperty $entry).DisplayVersion -eq $number)
Check "with the library as it was" ((Invoke-RestMethod "$site/api/works/1").citations.Count -eq 10)
Stop-Process $server

# The installer opened by hand finds the program open, closes it, and leaves nothing of the old one.
Set-Content "$app\backend\app\of_another_version.py" "x = 1"
Check "it updates with the program open" ((Invoke-Setup $Newer "update.log") -eq 0)
Check "the old program was closed" (Wait-NoneOfOurs)
Check "nothing is left of the old version" (-not (Test-Path "$app\backend\app\of_another_version.py"))
Check "Windows knows the new one: $((Get-ItemProperty $entry).DisplayVersion)" ((Get-ItemProperty $entry).DisplayVersion -ne (Get-Content "$app\instalado"))
Open-Cotejo | Out-Null
Check "the library is as it was" ((Invoke-RestMethod "$site/api/works/1").citations.Count -eq 10)
$opened = Get-Openings
Start-Process $shortcut -Wait
Check "a second click opens no other" ((Get-Openings) -eq $opened)
Check "it closes" ((Close-Cotejo) -eq 0)
Check "with no process left" (Wait-NoneOfOurs)

Open-Cotejo | Out-Null
$p = Start-Process "$app\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -PassThru -Wait
Check "it uninstalls with the program open" ($p.ExitCode -eq 0)
for ($n = 0; $n -lt 50 -and (Test-Path $app); $n++) { Start-Sleep -Milliseconds 200 }
Check "the folder of the program is gone" (-not (Test-Path $app))
Check "so are the shortcut and its entry" (-not (Test-Path $shortcut) -and -not (Test-Path $entry))
Check "and the library stayed" ((Get-Item "$data\meu_acervo.db").Length -gt 0)
Check "the log has no error" (-not (Select-String -Path "$data\logs\cotejo.log" -Pattern "Traceback|CRITICAL" -Quiet))
Write-Host "All is right."
