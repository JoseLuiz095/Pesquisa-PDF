$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LogDir = Join-Path $Root "LOGS"
$LogFile = Join-Path $LogDir "gerar_instalador.log"
$ReleaseDir = Join-Path $Root "SAIDA\RELEASE"
$AppDistDir = Join-Path $Root "SAIDA\APP"
$BuildDir = Join-Path $Root "SAIDA\BUILD"
$BuildEnv = Join-Path $Root ".buildenv"

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
if (Test-Path $LogFile) { Remove-Item $LogFile -Force }
Start-Transcript -Path $LogFile -Force | Out-Null

function Stop-WithError([string]$Message) {
    throw $Message
}

function Find-InnoSetup {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd -and (Test-Path -LiteralPath $cmd.Source)) {
        return $cmd.Source
    }

    $candidates = @()
    if ($env:LOCALAPPDATA) { $candidates += (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe") }
    if (${env:ProgramFiles(x86)}) { $candidates += (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe") }
    if ($env:ProgramFiles) { $candidates += (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe") }

    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { return $candidate }
    }

    $registryRoots = @(
        "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall",
        "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall",
        "HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"
    )
    foreach ($regRoot in $registryRoots) {
        if (-not (Test-Path $regRoot)) { continue }
        $items = Get-ChildItem $regRoot -ErrorAction SilentlyContinue
        foreach ($item in $items) {
            $props = Get-ItemProperty $item.PSPath -ErrorAction SilentlyContinue
            if ($props.DisplayName -like "Inno Setup 6*") {
                $installLocation = [string]$props.InstallLocation
                if ($installLocation) {
                    $candidate = Join-Path $installLocation "ISCC.exe"
                    if (Test-Path -LiteralPath $candidate) { return $candidate }
                }
            }
        }
    }

    # Winget normalmente instala por usuario neste local. Como ultimo fallback,
    # procura apenas dentro de LOCALAPPDATA\Programs, evitando varrer o disco todo.
    $localPrograms = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "Programs" } else { $null }
    if ($localPrograms -and (Test-Path $localPrograms)) {
        $found = Get-ChildItem -LiteralPath $localPrograms -Filter "ISCC.exe" -File -Recurse -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -match "Inno Setup 6" } |
            Select-Object -First 1
        if ($found) { return $found.FullName }
    }

    return $null
}

try {
    $Version = (Get-Content (Join-Path $Root "VERSAO.txt") -Raw).Trim()
    if ($Version -notmatch '^\d+\.\d+\.\d+$') {
        Stop-WithError "VERSAO.txt possui valor invalido: $Version"
    }

    Write-Host "============================================================"
    Write-Host "Pesquisa PDF - Gerador do Instalador EXE"
    Write-Host "============================================================"
    Write-Host ""
    Write-Host "Versao: $Version"
    Write-Host "Estrutura: APP / INSTALADOR / FERRAMENTAS / RUNTIME / SAIDA"
    Write-Host "Log: $LogFile"
    Write-Host ""

    Write-Host "[1/7] Preparando ambiente de compilacao..."
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $py -and -not $python) {
        Stop-WithError "Python 3 nao foi encontrado no computador de desenvolvimento."
    }

    if (-not (Test-Path (Join-Path $BuildEnv "Scripts\python.exe"))) {
        if ($py) {
            & $py.Source -3 -m venv $BuildEnv
        } else {
            & $python.Source -m venv $BuildEnv
        }
        if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao criar .buildenv." }
    }

    $buildPython = Join-Path $BuildEnv "Scripts\python.exe"
    & $buildPython -m pip install --disable-pip-version-check -q -r (Join-Path $Root "REQUISITOS\app.txt") -r (Join-Path $Root "REQUISITOS\build.txt")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao instalar dependencias de compilacao." }

    Write-Host "[2/7] Preparando OCR portatil..."
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "FERRAMENTAS\preparar_ocr_portatil.ps1") -Quiet
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao preparar OCR portatil." }

    Write-Host "[3/7] Gerando metadados da versao..."
    & $buildPython (Join-Path $Root "INSTALADOR\gerar_version_info.py") *> $null
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao gerar metadados da versao." }

    Write-Host "[4/7] Gerando PesquisaPDF.exe..."
    if (Test-Path $BuildDir) { Remove-Item $BuildDir -Recurse -Force }
    $appOutput = Join-Path $AppDistDir "PesquisaPDF"
    if (Test-Path $appOutput) { Remove-Item $appOutput -Recurse -Force }
    New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
    New-Item -ItemType Directory -Path $AppDistDir -Force | Out-Null

    & $buildPython -m PyInstaller --noconfirm --clean --workpath $BuildDir --distpath $AppDistDir (Join-Path $Root "INSTALADOR\PesquisaPDF.spec")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "PyInstaller retornou erro." }
    $appExe = Join-Path $AppDistDir "PesquisaPDF\PesquisaPDF.exe"
    if (-not (Test-Path $appExe)) { Stop-WithError "PesquisaPDF.exe nao foi gerado em SAIDA\APP\PesquisaPDF." }

    Write-Host "[5/7] Localizando Inno Setup 6..."
    $iscc = Find-InnoSetup
    if (-not $iscc) {
        if (Get-Command winget.exe -ErrorAction SilentlyContinue) {
            Write-Host "Inno Setup nao localizado. Solicitando instalacao/reparo pelo winget..."
            & winget install --id JRSoftware.InnoSetup --exact --silent --accept-package-agreements --accept-source-agreements
            Start-Sleep -Seconds 2
            $iscc = Find-InnoSetup
        }
    }

    if (-not $iscc) {
        $expectedUser = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe" } else { "" }
        Stop-WithError ("Inno Setup 6 esta instalado, mas ISCC.exe nao foi localizado. Caminho principal verificado: " + $expectedUser)
    }
    Write-Host "Compilador: $iscc"

    Write-Host "[6/7] Compilando PesquisaPDF-Setup.exe..."
    New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null
    $setup = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe"
    $shaFile = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe.sha256"
    Remove-Item $setup,$shaFile -Force -ErrorAction SilentlyContinue

    & $iscc "/DMyAppVersion=$Version" (Join-Path $Root "INSTALADOR\PesquisaPDF.iss")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "O compilador do Inno Setup retornou erro." }
    if (-not (Test-Path $setup)) { Stop-WithError "PesquisaPDF-Setup.exe nao foi gerado em SAIDA\RELEASE." }

    Write-Host "[7/7] Gerando SHA-256..."
    $hash = (Get-FileHash -Algorithm SHA256 $setup).Hash.ToLowerInvariant()
    Set-Content -Path $shaFile -Encoding ASCII -Value "$hash  PesquisaPDF-Setup.exe"

    Write-Host ""
    Write-Host "============================================================"
    Write-Host "SUCESSO"
    Write-Host "============================================================"
    Write-Host "Aplicativo: $appExe"
    Write-Host "Instalador: $setup"
    Write-Host "SHA-256:   $shaFile"
    Write-Host "Log:       $LogFile"
    Write-Host ""
    Write-Host "O usuario final precisa apenas do PesquisaPDF-Setup.exe."
    Stop-Transcript | Out-Null
    exit 0
}
catch {
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Red
    Write-Host "FALHA AO GERAR O INSTALADOR" -ForegroundColor Red
    Write-Host "============================================================" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host ""
    Write-Host "Log detalhado: $LogFile"
    try { Stop-Transcript | Out-Null } catch {}
    exit 1
}
