$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Write-Host "============================================================"
Write-Host "Pesquisa PDF - Diagnostico de Build"
Write-Host "============================================================"
Write-Host ""

Write-Host "Python:"
Get-Command py.exe,python.exe -ErrorAction SilentlyContinue | Select-Object Name,Source | Format-Table -AutoSize

Write-Host "Tesseract:"
$tc = @(
    (Get-Command tesseract.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    (Join-Path $env:ProgramFiles "Tesseract-OCR\tesseract.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Tesseract-OCR\tesseract.exe"),
    (Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR\tesseract.exe")
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique
$tc | ForEach-Object { Write-Host "  $_" }
if (-not $tc) { Write-Host "  NAO LOCALIZADO" }

Write-Host ""
Write-Host "Inno Setup / ISCC.exe:"
$ic = @(
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
    (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
    (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique
$ic | ForEach-Object { Write-Host "  $_" }
if (-not $ic) { Write-Host "  NAO LOCALIZADO" }

Write-Host ""
Write-Host "Git / GitHub CLI:"
Get-Command git.exe,gh.exe -ErrorAction SilentlyContinue | Select-Object Name,Source | Format-Table -AutoSize
