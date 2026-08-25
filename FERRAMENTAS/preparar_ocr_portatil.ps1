param(
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$RuntimeDir = Join-Path $Root "RUNTIME\tesseract"

function Find-Tesseract {
    $command = Get-Command tesseract.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }

    $candidates = @()
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles "Tesseract-OCR\tesseract.exe") }
    if (${env:ProgramFiles(x86)}) { $candidates += (Join-Path ${env:ProgramFiles(x86)} "Tesseract-OCR\tesseract.exe") }
    if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR\tesseract.exe") }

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
Write-Host "Preparando runtime OCR compacto de `"$sourceDir`"..."

if (Test-Path $RuntimeDir) {
    Remove-Item $RuntimeDir -Recurse -Force
}
New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null

# Copia somente os arquivos do diretorio principal (EXE/DLLs). Evita copiar
# documentacao, idiomas e diretorios que nao sao usados pelo aplicativo.
Get-ChildItem -LiteralPath $sourceDir -Force -File | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination $RuntimeDir -Force
}

$runtimeExe = Join-Path $RuntimeDir "tesseract.exe"
if (-not (Test-Path $runtimeExe)) {
    throw "tesseract.exe nao foi copiado para RUNTIME\tesseract."
}

$tessdata = Join-Path $RuntimeDir "tessdata"
New-Item -ItemType Directory -Path $tessdata -Force | Out-Null
$sourceTessdata = Join-Path $sourceDir "tessdata"

function Copy-Or-DownloadLanguage {
    param(
        [string]$Name,
        [string]$Url,
        [switch]$Optional
    )
    $dest = Join-Path $tessdata $Name
    $src = Join-Path $sourceTessdata $Name
    if (Test-Path -LiteralPath $src) {
        Copy-Item -LiteralPath $src -Destination $dest -Force
        return
    }
    try {
        $ProgressPreference = "SilentlyContinue"
        Invoke-WebRequest -UseBasicParsing $Url -OutFile $dest
    }
    catch {
        if (-not $Optional) { throw }
        Write-Warning "Nao foi possivel obter $Name."
    }
}

Copy-Or-DownloadLanguage -Name "eng.traineddata" -Url "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata"
Copy-Or-DownloadLanguage -Name "por.traineddata" -Url "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/por.traineddata" -Optional

& $runtimeExe --version *> $null
if ($LASTEXITCODE -ne 0) {
    throw "O Tesseract copiado nao conseguiu iniciar."
}

$runtimeBytes = (Get-ChildItem -LiteralPath $RuntimeDir -Recurse -File | Measure-Object -Property Length -Sum).Sum
$runtimeMB = [math]::Round($runtimeBytes / 1MB, 1)
Write-Host "OCR portatil preparado com sucesso em RUNTIME\tesseract ($runtimeMB MB)."
