param(
    [Parameter(Mandatory=$true)]
    [string]$Version
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $Root

if ($Version -notmatch '^\d+\.\d+\.\d+$') {
    throw "Versao invalida. Use o formato 1.5.3"
}
if (-not (Get-Command git.exe -ErrorAction SilentlyContinue)) {
    throw "Git nao encontrado."
}
if (-not (Get-Command gh.exe -ErrorAction SilentlyContinue)) {
    throw "GitHub CLI nao encontrado. Execute CONFIGURAR_GITHUB_PRIMEIRA_VEZ.bat."
}

gh auth status *> $null
if ($LASTEXITCODE -ne 0) {
    throw "GitHub CLI nao autenticado."
}

$Repo = "JoseLuiz095/Pesquisa-PDF"
$Tag = "v$Version"
$ReleaseDir = Join-Path $Root "SAIDA\RELEASE"
$Setup = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe"
$Sha = Join-Path $ReleaseDir "PesquisaPDF-Setup.exe.sha256"

Write-Host "[1/5] Atualizando VERSAO.txt para $Version..."
Set-Content -Path (Join-Path $Root "VERSAO.txt") -Value $Version -Encoding ASCII

Write-Host "[2/5] Gerando aplicativo e instalador..."
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root "FERRAMENTAS\gerar_instalador.ps1")
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar o instalador." }
if (-not (Test-Path $Setup) -or -not (Test-Path $Sha)) { throw "Instalador ou SHA-256 nao encontrado." }

Write-Host "[3/5] Enviando codigo para o GitHub..."
git add -A
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -m "release: v$Version"
    if ($LASTEXITCODE -ne 0) { throw "Falha ao criar commit." }
}
git push origin main
if ($LASTEXITCODE -ne 0) { throw "Falha ao enviar main para o GitHub." }

Write-Host "[4/5] Criando/atualizando Release $Tag..."
gh release view $Tag --repo $Repo *> $null
if ($LASTEXITCODE -eq 0) {
    gh release upload $Tag $Setup $Sha --repo $Repo --clobber
} else {
    gh release create $Tag $Setup $Sha --repo $Repo --title "Pesquisa PDF $Tag" --generate-notes
}
if ($LASTEXITCODE -ne 0) { throw "Falha ao publicar a Release." }

Write-Host "[5/5] Confirmando arquivos publicados..."
$assetsJson = gh release view $Tag --repo $Repo --json assets
if ($LASTEXITCODE -ne 0) { throw "Nao foi possivel confirmar a Release." }
$assets = $assetsJson | ConvertFrom-Json
$names = @($assets.assets.name)
if ($names -notcontains "PesquisaPDF-Setup.exe" -or $names -notcontains "PesquisaPDF-Setup.exe.sha256") {
    throw "Release criada, mas instalador/SHA-256 nao foram confirmados."
}

Write-Host ""
Write-Host "OK - Versao $Version publicada com sucesso."
Write-Host "Repositorio: https://github.com/$Repo"
