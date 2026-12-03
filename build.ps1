# Compila una version nueva de PitaStudio y abre la pagina para publicar el release.
# Uso:  .\build.ps1 -Version 1.0.1
param([Parameter(Mandatory = $true)][string]$Version)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$utf8 = New-Object Text.UTF8Encoding $false

$src = [IO.File]::ReadAllText("$PSScriptRoot\pitastudio.py", $utf8)
$src = $src -replace 'VERSION = "[^"]*"', "VERSION = `"$Version`""
[IO.File]::WriteAllText("$PSScriptRoot\pitastudio.py", $src, $utf8)

Write-Host "Compilando PitaStudio v$Version ..."
python -m PyInstaller --noconfirm --onefile --windowed --name "PitaStudio" --icon pitastudio.ico --add-data "ui.html;." --add-data "assets;assets" --splash assets\splash.png pitastudio.py --log-level WARN
if ($LASTEXITCODE -ne 0) { throw "Fallo la compilacion" }

Write-Host ""
Write-Host "Listo: dist\PitaStudio.exe (v$Version)" -ForegroundColor Green
Write-Host "1) En GitHub Desktop: Commit + Push"
Write-Host "2) En la pagina que se abre: arrastra dist\PitaStudio.exe y pulsa Publish release"
Start-Process explorer.exe "$PSScriptRoot\dist"
Start-Process "https://github.com/nerverlandcol-hue/PitaStudio/releases/new?tag=v$Version&title=PitaStudio%20v$Version"
