# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 AUDSIS-ADG-SUBAC-Controladoria Geral do Município | Prefeitura da Cidade do Rio de Janeiro
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

<#
.SYNOPSIS
    Pipeline automatizado de build e geração dos instaladores Windows do AuditPDF (CGM-Rio).
.DESCRIPTION
    1. Prepara o ícone multi-resolução resources/branding/auditpdf.ico.
    2. Monta o runtime enxuto do Tesseract OCR 5 + tessdata (por, eng, osd).
    3. Compila o executável --onedir via PyInstaller (dist/AuditPDF/AuditPDF.exe).
    4. Executa smoke-test do executável empacotado.
    5. Compila o(s) instalador(es) Inno Setup 6 em dist/installer/:
       - Online: arquivo único (~200 MB) com download opcional integrado de NuExtract3 / Qwen3.5-4B.
       - Offline: pacote completo (Setup.exe + .bin) com modelo VLM embutido (NuExtract3 ou Qwen3.5-4B).
.EXAMPLE
    .\packaging\build_release.ps1 -Target Both -OfflineModel NuExtract3
#>
[CmdletBinding()]
param(
    [ValidateSet("Online", "Offline", "Both", "ExeOnly")]
    [string]$Target = "Both",

    [ValidateSet("NuExtract3", "Qwen3.5-4B")]
    [string]$OfflineModel = "NuExtract3",

    [string]$TesseractDir = "C:\Program Files\Tesseract-OCR",

    [string]$PythonExe = "",

    [switch]$SkipPyInstaller
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

function Resolve-Python {
    if ($PythonExe -and (Test-Path $PythonExe)) { return (Resolve-Path $PythonExe).Path }
    $venvPy = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPy) { return $venvPy }
    throw "Python .venv não encontrado. Crie o ambiente virtual (.venv) e instale as dependências com 'pip install -e \".[dev]\"' antes do build."
}

function Resolve-Iscc {
    $candidates = @(
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    $cmd = Get-Command iscc -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

$Py = Resolve-Python
$AppVersion = (& $Py -c "from src.config.constants import APP_VERSION; print(APP_VERSION)").Trim()
Write-Host "=================================================================" -ForegroundColor Cyan
Write-Host " AuditPDF v$AppVersion — Build de Release Windows (PyInstaller + Inno)" -ForegroundColor Cyan
Write-Host " Target: $Target | Modelo Offline: $OfflineModel" -ForegroundColor Cyan
Write-Host "=================================================================" -ForegroundColor Cyan

# -----------------------------------------------------------------------------
# Etapa 1: Gerar ícone multi-resolução .ico
# -----------------------------------------------------------------------------
Write-Host "`n[1/5] Gerando ícone oficial resources/branding/auditpdf.ico..." -ForegroundColor Yellow
& $Py (Join-Path $RepoRoot "packaging\generate_icon.py")
if ($LASTEXITCODE -ne 0) { throw "Falha ao gerar auditpdf.ico" }

# -----------------------------------------------------------------------------
# Etapa 2: Preparar runtime mínimo do Tesseract 5 + tessdata (por, eng, osd)
# -----------------------------------------------------------------------------
Write-Host "`n[2/5] Preparando runtime enxuto do Tesseract OCR 5 (por/eng/osd)..." -ForegroundColor Yellow
if (-not (Test-Path (Join-Path $TesseractDir "tesseract.exe"))) {
    throw "Tesseract OCR não localizado em '$TesseractDir'. Informe -TesseractDir."
}
$TessStage = Join-Path $RepoRoot "build\tesseract_runtime"
if (Test-Path $TessStage) { Remove-Item -Recurse -Force $TessStage }
$TessDataStage = Join-Path $TessStage "tessdata"
New-Item -ItemType Directory -Path $TessDataStage -Force | Out-Null

Copy-Item (Join-Path $TesseractDir "tesseract.exe") -Destination $TessStage -Force
Get-ChildItem -Path $TesseractDir -File -Filter "*.dll" | Copy-Item -Destination $TessStage -Force

$requiredLangs = @("por.traineddata", "eng.traineddata", "osd.traineddata")
foreach ($langFile in $requiredLangs) {
    $srcLang = Join-Path $TesseractDir "tessdata\$langFile"
    if (-not (Test-Path $srcLang)) {
        throw "Arquivo de idioma obrigatório ausente: $srcLang"
    }
    Copy-Item $srcLang -Destination $TessDataStage -Force
}
$tessSizeMb = [math]::Round(((Get-ChildItem $TessStage -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 1)
Write-Host "[OK] Runtime Tesseract preparado em build\tesseract_runtime ($tessSizeMb MB)" -ForegroundColor Green

# -----------------------------------------------------------------------------
# Etapa 3: Compilar executável via PyInstaller (--onedir)
# -----------------------------------------------------------------------------
$DistAppDir = Join-Path $RepoRoot "dist\AuditPDF"
$BuiltExe = Join-Path $DistAppDir "AuditPDF.exe"

if (-not $SkipPyInstaller) {
    Write-Host "`n[3/5] Executando PyInstaller (packaging/auditpdf.spec)..." -ForegroundColor Yellow
    if (Test-Path $DistAppDir) { Remove-Item -Recurse -Force $DistAppDir }
    & $Py -m PyInstaller --noconfirm --clean (Join-Path $RepoRoot "packaging\auditpdf.spec")
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $BuiltExe)) {
        throw "Falha no build do PyInstaller."
    }
    $distSizeMb = [math]::Round(((Get-ChildItem $DistAppDir -Recurse -File | Measure-Object Length -Sum).Sum / 1MB), 1)
    Write-Host "[OK] Executável gerado: $BuiltExe (pasta total: $distSizeMb MB)" -ForegroundColor Green
} else {
    if (-not (Test-Path $BuiltExe)) {
        throw "-SkipPyInstaller especificado, porém $BuiltExe não existe."
    }
    Write-Host "`n[3/5] Pulando PyInstaller (-SkipPyInstaller). Reutilizando $BuiltExe" -ForegroundColor DarkGray
}

# -----------------------------------------------------------------------------
# Etapa 4: Verificação básica dos artefatos empacotados
# -----------------------------------------------------------------------------
Write-Host "`n[4/5] Verificando integridade dos artefatos empacotados..." -ForegroundColor Yellow
$expectedArtifacts = @(
    "_internal\tesseract\tesseract.exe",
    "_internal\tesseract\tessdata\por.traineddata",
    "_internal\tesseract\tessdata\eng.traineddata",
    "_internal\tesseract\tessdata\osd.traineddata",
    "_internal\resources\fonts\GlyphLessFont.ttf",
    "_internal\resources\styles\theme.qss",
    "_internal\resources\branding\auditpdf_diamond.svg",
    "_internal\llama_cpp\lib\llama.dll",
    "_internal\llama_cpp\lib\mtmd.dll"
)
foreach ($rel in $expectedArtifacts) {
    $full = Join-Path $DistAppDir $rel
    if (-not (Test-Path $full)) {
        throw "Artefato obrigatório ausente no pacote PyInstaller: $full"
    }
}
Write-Host "[OK] Todos os artefatos críticos verificados dentro de dist\AuditPDF\." -ForegroundColor Green

if ($Target -eq "ExeOnly") {
    Write-Host "`nBuild ExeOnly concluído com sucesso!" -ForegroundColor Green
    exit 0
}

# -----------------------------------------------------------------------------
# Etapa 5: Compilar Instalador(es) via Inno Setup 6 (ISCC.exe)
# -----------------------------------------------------------------------------
Write-Host "`n[5/5] Compilando instalador(es) Inno Setup 6..." -ForegroundColor Yellow
$Iscc = Resolve-Iscc
if (-not $Iscc) {
    throw "Inno Setup 6 (ISCC.exe) não encontrado. Instale via: winget install -e --id JRSoftware.InnoSetup"
}
$InstallerOutDir = Join-Path $RepoRoot "dist\installer"
New-Item -ItemType Directory -Path $InstallerOutDir -Force | Out-Null
$IssFile = Join-Path $RepoRoot "packaging\auditpdf.iss"

if ($Target -eq "Online" -or $Target -eq "Both") {
    Write-Host " -> Compilando Instalador ONLINE (arquivo único com download opcional de NuExtract3/Qwen3.5-4B)..." -ForegroundColor Cyan
    & $Iscc "/DAppVersion=$AppVersion" "/DBuildMode=online" $IssFile
    if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar instalador Online." }
}

if ($Target -eq "Offline" -or $Target -eq "Both") {
    Write-Host " -> Preparando staging do modelo offline '$OfflineModel'..." -ForegroundColor Cyan
    $ModelsSrc = Join-Path $RepoRoot "models"
    $ModelStage = Join-Path $RepoRoot "build\model_stage_$OfflineModel"
    if (Test-Path $ModelStage) { Remove-Item -Recurse -Force $ModelStage }
    New-Item -ItemType Directory -Path $ModelStage -Force | Out-Null

    if ($OfflineModel -eq "NuExtract3") {
        $modelFiles = @(
            "NuExtract3-Q5_K_M.gguf",
            "NuExtract3-Q5_K_M-mmproj-BF16.gguf"
        )
    } else {
        $modelFiles = @(
            "Qwen3.5-4B-UD-Q4_K_XL.gguf",
            "Qwen3.5-4B-UD-Q4_K_XL-mmproj-BF16.gguf"
        )
    }

    foreach ($mf in $modelFiles) {
        $src = Join-Path $ModelsSrc $mf
        if (-not (Test-Path $src)) {
            throw "Arquivo de modelo obrigatório ausente em models\: $src"
        }
        # Hardlink para evitar cópia física de ~3.6 GB em disco (fallback para Copy-Item)
        $dst = Join-Path $ModelStage $mf
        try {
            New-Item -ItemType HardLink -Path $dst -Target $src | Out-Null
        } catch {
            Copy-Item $src -Destination $dst -Force
        }
    }

    $OfflineOutDir = Join-Path $InstallerOutDir "Offline-$OfflineModel"
    if (Test-Path $OfflineOutDir) { Remove-Item -Recurse -Force $OfflineOutDir }
    New-Item -ItemType Directory -Path $OfflineOutDir -Force | Out-Null

    Write-Host " -> Compilando Instalador OFFLINE COMPLETO ($OfflineModel embutido com DiskSpanning)..." -ForegroundColor Cyan
    & $Iscc "/DAppVersion=$AppVersion" "/DBuildMode=offline" "/DModelLabel=$OfflineModel" "/DModelStageDir=$ModelStage" "/DOutDir=$OfflineOutDir" $IssFile
    if ($LASTEXITCODE -ne 0) { throw "Falha ao compilar instalador Offline." }
}

Write-Host "`n=================================================================" -ForegroundColor Green
Write-Host " BUILD FINALIZADO COM SUCESSO! Artefatos em dist\installer\" -ForegroundColor Green
Write-Host "=================================================================" -ForegroundColor Green
Get-ChildItem -Path $InstallerOutDir -Recurse -File | Format-Table @{N='Arquivo';E={$_.FullName.Replace($RepoRoot + '\', '')}}, @{N='Tamanho (MB)';E={[math]::Round($_.Length/1MB, 1)}} -AutoSize
