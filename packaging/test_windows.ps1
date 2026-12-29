# Prueft die installierte Anwendung: Installation, Rechnung, Fenster, sauberes Beenden.
param([switch]$Live)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$app = "$env:LOCALAPPDATA\Programs\Allokations-Navigator"
$data = "$env:LOCALAPPDATA\Allokations-Navigator"

function Save-Screen($name) {
    Add-Type -AssemblyName System.Windows.Forms, System.Drawing
    $b = [System.Windows.Forms.SystemInformation]::VirtualScreen
    $bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
    [System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
    $bmp.Save("$PWD\$name.jpg", [System.Drawing.Imaging.ImageFormat]::Jpeg)
    # Artefakte sind aus der Entwicklungsumgebung nicht ladbar, das Protokoll schon
    # (in Stuecken: sehr lange Zeilen schneiden das Protokoll ab)
    $text = [Convert]::ToBase64String([IO.File]::ReadAllBytes("$PWD\$name.jpg"))
    for ($i = 0; $i -lt $text.Length; $i += 2000) {
        Write-Host "SCREEN $name $($text.Substring($i, [Math]::Min(2000, $text.Length - $i)))"
    }
}

Write-Host "== Virenpruefung mit Microsoft Defender"
$scanner = Get-ChildItem "$env:ProgramData\Microsoft\Windows Defender\Platform\*\MpCmdRun.exe" -ErrorAction SilentlyContinue | Select-Object -Last 1
if (-not $scanner) { $scanner = Get-Item "$env:ProgramFiles\Windows Defender\MpCmdRun.exe" }
& $scanner.FullName -SignatureUpdate | Out-Host
foreach ($target in "dist\Allokations-Navigator-Setup.exe", "dist\Allokations-Navigator") {
    & $scanner.FullName -Scan -ScanType 3 -File (Resolve-Path $target).Path -DisableRemediation | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Defender meldet einen Fund oder Fehler bei $target ($LASTEXITCODE)" }
}

Write-Host "== Installation"
$p = Start-Process "dist\Allokations-Navigator-Setup.exe" "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -Wait -PassThru
if ($p.ExitCode -ne 0) { throw "Setup: $($p.ExitCode)" }
if (-not (Test-Path "$app\Allokations-Navigator.exe")) { throw "Programm fehlt in $app" }
if (-not (Test-Path "$([Environment]::GetFolderPath('Desktop'))\Allokations-Navigator.lnk")) { throw "Desktop-Symbol fehlt" }

Write-Host "== Monatslauf mit Demo-Daten"
& "$app\navigator-cli.exe" monthly --demo 2>$null
if ($LASTEXITCODE -ne 0) { Get-Content "$data\data_demo\runs\navigator.log" -Tail 40; throw "Monatslauf Demo: $LASTEXITCODE" }

foreach ($profil in "defensiv", "offensiv") {
    Write-Host "== Profil $profil"
    [IO.File]::WriteAllText("$data\demo_einstellungen.json", "{""profil"": ""$profil"", ""aktienregionen"": ""einfach""}")
    & "$app\navigator-cli.exe" recommend --demo --simulations 0 2>$null | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Profil ${profil}: $LASTEXITCODE" }
    & "$app\navigator-cli.exe" report --demo 2>$null | Out-Host
    $kopf = Select-String -Path "$data\reports_demo\monthly_latest.md" -Pattern "Anlegerprofil" | Select-Object -First 1
    if ($LASTEXITCODE -ne 0 -or $kopf.Line -notmatch $profil) { throw "Bericht nennt Profil $profil nicht" }
}
Remove-Item "$data\demo_einstellungen.json"
& "$app\navigator-cli.exe" recommend --demo --simulations 0 2>$null | Out-Null
& "$app\navigator-cli.exe" report --demo 2>$null | Out-Null

if ($Live) {
    Write-Host "== Monatslauf mit echten Daten"
    & "$app\navigator-cli.exe" monthly 2>$null
    if ($LASTEXITCODE -ne 0) { Get-Content "$data\reports\monthly_latest.md" -Tail 30; throw "Monatslauf echt: $LASTEXITCODE" }
}

function Test-Window($name, $arguments) {
    Write-Host "== Fenster: $name"
    if ($arguments) { $w = Start-Process "$app\Allokations-Navigator.exe" $arguments -PassThru }
    else { $w = Start-Process "$app\Allokations-Navigator.exe" -PassThru }
    Start-Sleep 60
    Save-Screen $name
    $w.Refresh()
    if ($w.HasExited) { Get-Content "$data\data*\runs\app.log", "$data\data*\runs\server.log" -Tail 30; throw "Fenster beendet: $($w.ExitCode)" }
    if ($w.MainWindowTitle -ne "Allokations-Navigator") { throw "Fenstertitel: '$($w.MainWindowTitle)'" }
    $second = Start-Process "$app\Allokations-Navigator.exe" -PassThru
    if (-not $second.WaitForExit(30000)) { throw "Zweiter Start oeffnet ein zweites Fenster" }
    $null = $w.CloseMainWindow()
    if (-not $w.WaitForExit(30000)) { throw "Fenster schliesst nicht" }
    Start-Sleep 3
    $left = Get-Process navigator-cli, Allokations-Navigator -ErrorAction SilentlyContinue
    if ($left) { throw "Nach dem Schliessen laufen noch: $($left.Name -join ', ')" }
    Write-Host "   Titel richtig, zweiter Start ohne zweites Fenster, sauber beendet"
}
Remove-Item Env:FRED_API_KEY, Env:TIINGO_API_KEY -ErrorAction SilentlyContinue
if ($Live) { Test-Window "echt" "" } else { Test-Window "ersteinrichtung" "" }
Test-Window "demo" "--demo"
$env:NAVIGATOR_PAGE = "So funktioniert es"
Test-Window "video" "--demo"
Remove-Item Env:NAVIGATOR_PAGE
Write-Output "Alle Pruefungen bestanden."
