param(
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

$LogDir = Join-Path $Root "LOGS"
$LogFile = Join-Path $LogDir "publicar_versao.log"
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
if (Test-Path $LogFile) { Remove-Item $LogFile -Force }
Start-Transcript -Path $LogFile -Force | Out-Null

function Stop-WithError([string]$Message) { throw $Message }

function Invoke-Git {
    param([Parameter(ValueFromRemainingArguments=$true)][string[]]$GitArgs)
    & git.exe @GitArgs
    if ($LASTEXITCODE -ne 0) {
        Stop-WithError ("Falha no Git: git " + ($GitArgs -join " "))
    }
}

function Find-Gh {
    $cmd = Get-Command gh.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidate = "C:\Program Files\GitHub CLI\gh.exe"
    if (Test-Path $candidate) { return $candidate }
    return $null
}

function Get-SuggestedVersion {
    $file = Join-Path $Root "VERSAO.txt"
    $current = if (Test-Path $file) { (Get-Content $file -Raw).Trim() } else { "" }
    if ($current -match '^\d+\.\d+\.\d+$') { return $current }
    return "1.0.0"
}

function Test-GhAuthenticated {
    param([string]$GhPath)
    $oldPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $GhPath auth status 1>$null 2>$null
        return ($LASTEXITCODE -eq 0)
    }
    finally {
        $ErrorActionPreference = $oldPreference
    }
}

try {
    $Repo = "JoseLuiz095/Pesquisa-PDF"
    $RepoUrl = "https://github.com/$Repo.git"
    $Suggested = Get-SuggestedVersion

    if ([string]::IsNullOrWhiteSpace($Version)) {
        $typed = Read-Host "Informe a versao que deseja publicar [$Suggested]"
        $Version = if ([string]::IsNullOrWhiteSpace($typed)) { $Suggested } else { $typed.Trim() }
    }
    if ($Version -notmatch '^\d+\.\d+\.\d+$') {
        Stop-WithError "Versao invalida. Use o formato 1.5.4"
    }

    Write-Host "============================================================"
    Write-Host "Pesquisa PDF - Publicacao automatica"
    Write-Host "============================================================"
    Write-Host "Versao:      $Version"
    Write-Host "Repositorio: $RepoUrl"
    Write-Host "Log:         $LogFile"
    Write-Host ""

    if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) {
        Stop-WithError "Git nao encontrado. Instale Git for Windows."
    }

    $gh = Find-Gh
    if (-not $gh -and (Get-Command winget.exe -ErrorAction SilentlyContinue)) {
        Write-Host "GitHub CLI nao encontrado. Instalando pelo winget..."
        & winget install --id GitHub.cli --exact --silent --accept-package-agreements --accept-source-agreements
        $gh = Find-Gh
    }
    if (-not $gh) { Stop-WithError "GitHub CLI nao encontrado." }

    if (-not (Test-GhAuthenticated -GhPath $gh)) {
        Write-Host "Autenticacao GitHub necessaria. Abrindo login..."
        & $gh auth login --web --git-protocol https
        if ($LASTEXITCODE -ne 0) { Stop-WithError "Nao foi possivel autenticar no GitHub." }
    }

    Write-Host "[1/6] Preparando repositorio Git..."
    $newRepo = -not (Test-Path (Join-Path $Root ".git"))
    if ($newRepo) {
        Invoke-Git init
        Invoke-Git branch -M main
    }

    # Nao usa 'git remote get-url origin' como teste, porque a ausencia do
    # origin gera stderr e interrompe o PowerShell 5.1 com ErrorActionPreference=Stop.
    $remotes = @(& git.exe remote)
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Nao foi possivel listar os remotos Git." }

    if ($remotes -contains "origin") {
        Invoke-Git remote set-url origin $RepoUrl
        Write-Host "  origin existente atualizado para: $RepoUrl"
    }
    else {
        Invoke-Git remote add origin $RepoUrl
        Write-Host "  origin criado: $RepoUrl"
    }

    Write-Host "  Consultando origin/main..."
    Invoke-Git fetch origin main

    if ($newRepo) {
        # Ancora os arquivos do ZIP no historico remoto, mas mantem os arquivos
        # atuais no diretorio de trabalho para que entrem no novo commit.
        Invoke-Git reset origin/main
        Invoke-Git branch -M main
        Write-Host "  Pasta nova vinculada ao historico de origin/main."
    }

    Write-Host "[2/6] Atualizando VERSAO.txt para $Version..."
    Set-Content -Path (Join-Path $Root "VERSAO.txt") -Value $Version -Encoding ASCII

    Write-Host "[3/6] Gerando aplicativo e instalador..."
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "FERRAMENTAS\gerar_instalador.ps1")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao gerar o instalador." }

    $ReleaseDir = Join-Path $Root "SAIDA\RELEASE"
    $Setup = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe"
    $Sha = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe.sha256"
    if (-not (Test-Path $Setup) -or -not (Test-Path $Sha)) {
        Stop-WithError "Instalador ou SHA-256 nao encontrado em SAIDA\RELEASE."
    }

    Write-Host "[4/6] Enviando codigo para a branch main..."
    Invoke-Git add -A
    & git.exe diff --cached --quiet
    $hasChanges = ($LASTEXITCODE -ne 0)
    if ($hasChanges) {
        Invoke-Git commit -m "release: v$Version"
    }
    else {
        Write-Host "  Nenhuma alteracao de codigo pendente para commit."
    }
    Invoke-Git push origin main

    Write-Host "[5/6] Criando Release v$Version com instalador..."
    $Tag = "v$Version"

    # 'gh release view TAG' falha quando a Release nao existe. Em PowerShell
    # 5.1 isso pode encerrar o script antes de chegarmos ao 'release create'.
    # A listagem abaixo sempre retorna com sucesso e permite testar a tag sem erro.
    $releaseListJson = & $gh release list --repo $Repo --limit 100 --json tagName
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Nao foi possivel listar as Releases do GitHub." }
    $existingTags = @()
    if (-not [string]::IsNullOrWhiteSpace($releaseListJson)) {
        $existingTags = @((($releaseListJson | ConvertFrom-Json) | ForEach-Object { $_.tagName }))
    }

    if ($existingTags -contains $Tag) {
        Write-Host "  Release $Tag ja existe. Atualizando os arquivos..."
        & $gh release upload $Tag $Setup $Sha --repo $Repo --clobber
        if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao atualizar os arquivos da Release $Tag." }
    }
    else {
        Write-Host "  Criando nova Release $Tag..."
        & $gh release create $Tag $Setup $Sha --repo $Repo --title "Pesquisa PDF $Tag" --generate-notes --latest
        if ($LASTEXITCODE -ne 0) { Stop-WithError "Falha ao criar a Release $Tag." }
    }

    # Para Release ja existente, garante que ela seja considerada a latest.
    & $gh release edit $Tag --repo $Repo --latest
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Release criada, mas nao foi possivel marca-la como latest." }

    Write-Host "[6/6] Validando a Release publicada..."
    $releaseJson = & $gh release view $Tag --repo $Repo --json url,tagName,isLatest,assets
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Nao foi possivel confirmar a Release." }
    $release = $releaseJson | ConvertFrom-Json
    $names = @($release.assets.name)
    if ($names -notcontains "PesquisaPDF-Setup.exe" -or $names -notcontains "PesquisaPDF-Setup.exe.sha256") {
        Stop-WithError "Release criada, mas PesquisaPDF-Setup.exe e/ou SHA-256 nao foram confirmados."
    }

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host "PUBLICACAO CONCLUIDA" -ForegroundColor Green
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host "Versao:  v$Version"
    Write-Host "Release: $($release.url)"
    Write-Host "Assets:  PesquisaPDF-Setup.exe + SHA-256"
    Write-Host ""
    Write-Host "O aplicativo passa a detectar esta versao em releases/latest."
    Stop-Transcript | Out-Null
    exit 0
}
catch {
    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Red
    Write-Host "FALHA NA PUBLICACAO" -ForegroundColor Red
    Write-Host "============================================================" -ForegroundColor Red
    Write-Host $_.Exception.Message -ForegroundColor Red
    Write-Host "Log: $LogFile"
    try { Stop-Transcript | Out-Null } catch {}
    exit 1
}
