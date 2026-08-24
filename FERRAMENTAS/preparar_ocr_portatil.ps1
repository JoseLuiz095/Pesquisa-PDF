param(
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RuntimeDir = Join-Path $Root "RUNTIME\tesseract"

function Find-Tesseract {
    $command = Get-Command tesseract.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $candidates = @(
        (Join-Path $env:ProgramFiles "Tesseract-OCR\tesseract.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Tesseract-OCR\tesseract.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR\tesseract.exe")
    ) | Where-Object { $_ }

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }
    return $null
}

if (-not $Quiet) {
    Write-Host "============================================================"
    Write-Host "Pesquisa PDF - Preparar OCR portatil"
    Write-Host "============================================================"
    Write-Host ""
}

$tesseractExe = Find-Tesseract
if (-not $tesseractExe) {
    Write-Host "Tesseract nao encontrado. Tentando instalar pelo winget..."
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        throw "Tesseract nao encontrado e winget indisponivel."
    }

    & winget install --id UB-Mannheim.TesseractOCR --exact --silent --accept-package-agreements --accept-source-agreements
    Start-Sleep -Seconds 2
    $tesseractExe = Find-Tesseract
}

if (-not $tesseractExe) {
    throw "Nao foi possivel localizar o Tesseract OCR apos a instalacao."
}

$sourceDir = Split-Path -Parent $tesseractExe
Write-Host "Copiando runtime OCR de `"$sourceDir`"..."

if (Test-Path $RuntimeDir) {
    Remove-Item $RuntimeDir -Recurse -Force
}
New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null

Get-ChildItem -LiteralPath $sourceDir -Force | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $RuntimeDir -Recurse -Force
}

$runtimeExe = Join-Path $RuntimeDir "tesseract.exe"
if (-not (Test-Path $runtimeExe)) {
    throw "tesseract.exe nao foi copiado para RUNTIME\tesseract."
}

$tessdata = Join-Path $RuntimeDir "tessdata"
New-Item -ItemType Directory -Path $tessdata -Force | Out-Null

$eng = Join-Path $tessdata "eng.traineddata"
$por = Join-Path $tessdata "por.traineddata"
$ProgressPreference = "SilentlyContinue"
if (-not (Test-Path $eng)) {
    Write-Host "Baixando idioma OCR ingles..."
    Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata" -OutFile $eng
}
if (-not (Test-Path $por)) {
    Write-Host "Baixando idioma OCR portugues..."
    try {
        Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/por.traineddata" -OutFile $por
    } catch {
        Write-Warning "Nao foi possivel baixar por.traineddata. OCR continuara com ingles."
    }
}

& $runtimeExe --version *> $null
if ($LASTEXITCODE -ne 0) {
    throw "O Tesseract copiado nao conseguiu iniciar."
}

Write-Host "OCR portatil preparado com sucesso em RUNTIME\tesseract."
