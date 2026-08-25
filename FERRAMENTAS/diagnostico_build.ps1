$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Write-Host "============================================================"
Write-Host "Pesquisa PDF - Diagnostico de Build"
Write-Host "============================================================"
Write-Host ""

function Show-Drive([string]$Label, [string]$PathValue) {
    try {
        $driveRoot = [System.IO.Path]::GetPathRoot([System.IO.Path]::GetFullPath($PathValue))
        $drive = New-Object System.IO.DriveInfo($driveRoot)
        $free = [math]::Round($drive.AvailableFreeSpace / 1GB, 2)
        $total = [math]::Round($drive.TotalSize / 1GB, 2)
        Write-Host ("{0}: {1} GB livres de {2} GB ({3})" -f $Label,$free,$total,$driveRoot)
    } catch {}
}

Write-Host "Espaco em disco:"
Show-Drive "  Projeto" $Root
$buildHome = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "PesquisaPDFBuild" } else { $env:TEMP }
Show-Drive "  Build" $buildHome
Write-Host "  Recomendado: pelo menos 2 GB livres antes de compilar."

Write-Host ""
Write-Host "Python:"
Get-Command py.exe,python.exe -ErrorAction SilentlyContinue | Select-Object Name,Source | Format-Table -AutoSize

Write-Host "Tesseract:"
$tc = @()
$cmdTc = Get-Command tesseract.exe -ErrorAction SilentlyContinue
if ($cmdTc) { $tc += $cmdTc.Source }
if ($env:ProgramFiles) { $tc += (Join-Path $env:ProgramFiles "Tesseract-OCR\tesseract.exe") }
if (${env:ProgramFiles(x86)}) { $tc += (Join-Path ${env:ProgramFiles(x86)} "Tesseract-OCR\tesseract.exe") }
if ($env:LOCALAPPDATA) { $tc += (Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR\tesseract.exe") }
$tc = $tc | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique
$tc | ForEach-Object { Write-Host "  $_" }
if (-not $tc) { Write-Host "  NAO LOCALIZADO" }

Write-Host ""
Write-Host "Inno Setup / ISCC.exe:"
$ic = @()
$cmdIscc = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($cmdIscc) { $ic += $cmdIscc.Source }
if ($env:LOCALAPPDATA) { $ic += (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe") }
if (${env:ProgramFiles(x86)}) { $ic += (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe") }
if ($env:ProgramFiles) { $ic += (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe") }
$ic = $ic | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique
$ic | ForEach-Object { Write-Host "  $_" }
if (-not $ic) { Write-Host "  NAO LOCALIZADO" }

Write-Host ""
Write-Host "Git / GitHub CLI:"
Get-Command git.exe,gh.exe -ErrorAction SilentlyContinue | Select-Object Name,Source | Format-Table -AutoSize
