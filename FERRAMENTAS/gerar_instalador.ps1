$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$LogDir = Join-Path $Root "LOGS"
$LogFile = Join-Path $LogDir "gerar_instalador.log"
$ReleaseDir = Join-Path $Root "SAIDA\RELEASE"
$AppDistDir = Join-Path $Root "SAIDA\APP"
$BuildDir = Join-Path $Root "SAIDA\BUILD"

# Ambiente de build compartilhado fora da pasta de cada versao. Assim extrair
# uma nova versao nao cria outro venv de centenas de MB em Downloads.
$BuildHome = if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA "PesquisaPDFBuild" } else { Join-Path $env:TEMP "PesquisaPDFBuild" }
$BuildEnv = Join-Path $BuildHome "venv"
$MinFreeBytes = 3GB

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
if (Test-Path $LogFile) { Remove-Item $LogFile -Force }
Start-Transcript -Path $LogFile -Force | Out-Null

function Stop-WithError([string]$Message) { throw $Message }

function Get-FreeBytes([string]$PathValue) {
    $full = [System.IO.Path]::GetFullPath($PathValue)
    $rootPath = [System.IO.Path]::GetPathRoot($full)
    $drive = New-Object System.IO.DriveInfo($rootPath)
    return [int64]$drive.AvailableFreeSpace
}

function Format-GB([int64]$Bytes) {
    return ([math]::Round($Bytes / 1GB, 2)).ToString("0.00") + " GB"
}

function Assert-FreeSpace([string]$Stage) {
    $projectFree = Get-FreeBytes $Root
    $buildFree = Get-FreeBytes $BuildHome
    Write-Host "  Espaco livre no projeto: $(Format-GB $projectFree)"
    if ([System.IO.Path]::GetPathRoot($Root) -ne [System.IO.Path]::GetPathRoot($BuildHome)) {
        Write-Host "  Espaco livre no build:   $(Format-GB $buildFree)"
    }
    if ($projectFree -lt $MinFreeBytes -or $buildFree -lt $MinFreeBytes) {
        Stop-WithError (
            "Espaco livre insuficiente para $Stage. Libere pelo menos 3 GB no disco. " +
            "Apague pastas antigas PesquisaPDF_Desktop_V1_* em Downloads (principalmente .buildenv, SAIDA e RUNTIME) " +
            "e esvazie a Lixeira antes de tentar novamente."
        )
    }
}

function Remove-BuildArtifacts {
    Write-Host "  Limpando temporarios de compilacoes anteriores..."
    foreach ($path in @($BuildDir, (Join-Path $AppDistDir "PesquisaPDF"))) {
        if (Test-Path $path) {
            Remove-Item $path -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    # Remove o venv legado que ficava dentro de cada ZIP antigo, caso exista
    # nesta pasta. O venv atual e compartilhado em LocalAppData.
    $legacyVenv = Join-Path $Root ".buildenv"
    if (Test-Path $legacyVenv) {
        Remove-Item $legacyVenv -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Find-InnoSetup {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd -and (Test-Path -LiteralPath $cmd.Source)) { return $cmd.Source }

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
        foreach ($item in (Get-ChildItem $regRoot -ErrorAction SilentlyContinue)) {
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
    return $null
}

try {
    $Version = (Get-Content (Join-Path $Root "VERSAO.txt") -Raw).Trim()
    if ($Version -notmatch '^\d+\.\d+\.\d+$') { Stop-WithError "VERSAO.txt possui valor invalido: $Version" }

    Write-Host "============================================================"
    Write-Host "Pesquisa PDF - Gerador do Instalador EXE"
    Write-Host "============================================================"
    Write-Host ""
    Write-Host "Versao: $Version"
    Write-Host "Build compartilhado: $BuildHome"
    Write-Host "Log: $LogFile"
    Write-Host ""

    Remove-BuildArtifacts
    Assert-FreeSpace "iniciar o build"

    Write-Host "[1/10] Preparando ambiente de compilacao..."
    New-Item -ItemType Directory -Path $BuildHome -Force | Out-Null
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    if (-not $py -and -not $python) { Stop-WithError "Python 3 nao foi encontrado no computador de desenvolvimento." }

    if (-not (Test-Path (Join-Path $BuildEnv "Scripts\python.exe"))) {
        if ($py) { & $py.Source -3 -m venv $BuildEnv } else { & $python.Source -m venv $BuildEnv }
        if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao criar o ambiente compartilhado de build." }
    }

    $buildPython = Join-Path $BuildEnv "Scripts\python.exe"
    & $buildPython -m pip install --disable-pip-version-check --no-cache-dir -q -r (Join-Path $Root "REQUISITOS\app.txt") -r (Join-Path $Root "REQUISITOS\build.txt")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao instalar dependencias de compilacao." }

    Write-Host "[2/10] Preparando OCR portatil compacto..."
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "FERRAMENTAS\preparar_ocr_portatil.ps1") -Quiet
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao preparar OCR portatil." }

    Assert-FreeSpace "compilar o executavel"

    Write-Host "[3/10] Gerando metadados da versao..."
    & $buildPython (Join-Path $Root "INSTALADOR\gerar_version_info.py") *> $null
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao gerar metadados da versao." }

    Write-Host "[4/10] Gerando PesquisaPDF.exe..."
    New-Item -ItemType Directory -Path $BuildDir -Force | Out-Null
    New-Item -ItemType Directory -Path $AppDistDir -Force | Out-Null
    & $buildPython -m PyInstaller --noconfirm --clean --workpath $BuildDir --distpath $AppDistDir (Join-Path $Root "INSTALADOR\PesquisaPDF.spec")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "PyInstaller retornou erro." }
    $appExe = Join-Path $AppDistDir "PesquisaPDF\PesquisaPDF.exe"
    if (-not (Test-Path $appExe)) { Stop-WithError "PesquisaPDF.exe nao foi gerado em SAIDA\APP\PesquisaPDF." }

    Write-Host "[5/10] Localizando Inno Setup 6..."
    $iscc = Find-InnoSetup
    if (-not $iscc -and (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        Write-Host "Inno Setup nao localizado. Solicitando instalacao pelo winget..."
        & winget install --id JRSoftware.InnoSetup --exact --silent --accept-package-agreements --accept-source-agreements
        Start-Sleep -Seconds 2
        $iscc = Find-InnoSetup
    }
    if (-not $iscc) { Stop-WithError "Inno Setup 6 nao foi localizado." }
    Write-Host "Compilador: $iscc"

    Assert-FreeSpace "gerar o instalador"

    Write-Host "[6/10] Compilando PesquisaPDF-Setup.exe..."
    New-Item -ItemType Directory -Path $ReleaseDir -Force | Out-Null
    $setup = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe"
    $shaFile = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe.sha256"
    Remove-Item $setup,$shaFile -Force -ErrorAction SilentlyContinue
    & $iscc "/DMyAppVersion=$Version" (Join-Path $Root "INSTALADOR\PesquisaPDF.iss")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "O compilador do Inno Setup retornou erro." }
    if (-not (Test-Path $setup)) { Stop-WithError "PesquisaPDF-Setup.exe nao foi gerado em SAIDA\RELEASE." }

    Write-Host "[7/10] Gerando SHA-256..."
    $hash = (Get-FileHash -Algorithm SHA256 $setup).Hash.ToLowerInvariant()
    Set-Content -Path $shaFile -Encoding ASCII -Value "$hash  PesquisaPDF-Setup.exe"

    Assert-FreeSpace "gerar o pacote portatil"
    Write-Host "[8/10] Montando versao portatil sem instalacao..."
    $portableRoot = Join-Path $AppDistDir "PesquisaPDF"
    $portableRuntime = Join-Path $portableRoot "runtime\tesseract"
    New-Item -ItemType Directory -Path $portableRuntime -Force | Out-Null
    Copy-Item -Path (Join-Path $Root "RUNTIME\tesseract\*") -Destination $portableRuntime -Recurse -Force
    Copy-Item -Path (Join-Path $Root "VERSAO.txt") -Destination (Join-Path $portableRoot "VERSAO.txt") -Force
    $portableReadme = @"
PESQUISA PDF - VERSAO PORTATIL v$Version

1. Extraia TODO o conteudo deste ZIP para uma pasta comum do usuario.
2. Execute PesquisaPDF.exe.
3. Nao precisa instalar Python, Tesseract ou usar usuario administrador.

IMPORTANTE:
- Nao execute arquivos da pasta _internal manualmente.
- Mantenha a pasta runtime junto do PesquisaPDF.exe.
- Para uso normal na empresa, o PesquisaPDF-Setup.exe continua sendo a opcao recomendada.
"@
    Set-Content -Path (Join-Path $portableRoot "LEIA-ME-USUARIO.txt") -Value $portableReadme -Encoding UTF8

    Write-Host "[9/10] Compactando PesquisaPDF-Portatil..."
    $portableZip = Join-Path $ReleaseDir "PesquisaPDF-Portatil-v$Version.zip"
    $portableSha = "$portableZip.sha256"
    Remove-Item $portableZip,$portableSha -Force -ErrorAction SilentlyContinue
    Compress-Archive -Path (Join-Path $portableRoot "*") -DestinationPath $portableZip -CompressionLevel Optimal -Force
    if (-not (Test-Path $portableZip)) { Stop-WithError "Falha ao gerar o pacote portatil." }
    $portableHash = (Get-FileHash -Algorithm SHA256 $portableZip).Hash.ToLowerInvariant()
    Set-Content -Path $portableSha -Encoding ASCII -Value "$portableHash  $(Split-Path $portableZip -Leaf)"

    Write-Host "[10/10] Limpando temporarios do build..."
    # O instalador ja contem o aplicativo e o OCR. Mantemos apenas Setup + SHA.
    foreach ($path in @($BuildDir, (Join-Path $AppDistDir "PesquisaPDF"), (Join-Path $Root "RUNTIME\tesseract"))) {
        if (Test-Path $path) { Remove-Item $path -Recurse -Force -ErrorAction SilentlyContinue }
    }

    Write-Host ""
    Write-Host "============================================================"
    Write-Host "SUCESSO"
    Write-Host "============================================================"
    Write-Host "Instalador: $setup"
    Write-Host "SHA-256:   $shaFile"
    Write-Host "Portatil:   $portableZip"
    Write-Host "SHA port.:  $portableSha"
    Write-Host "Build env:  $BuildEnv (reutilizado nas proximas versoes)"
    Write-Host "Log:       $LogFile"
    Write-Host ""
    Write-Host "Temporarios SAIDA\BUILD, SAIDA\APP e RUNTIME\tesseract foram removidos."
    Write-Host "Usuario final: use PesquisaPDF-Setup.exe; se instalacao for bloqueada, use PesquisaPDF-Portatil-v$Version.zip."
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
