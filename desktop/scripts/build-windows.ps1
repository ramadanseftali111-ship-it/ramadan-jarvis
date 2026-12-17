# Builds the Windows installer: MERIS_<version>_x64-setup.exe
# Requirements on the build PC: Node 22 + Corepack, Python 3.11, Rust (rustup), internet for the first run.
# Usage (PowerShell, repo root):  powershell -ExecutionPolicy Bypass -File desktop\scripts\build-windows.ps1
param()
$ErrorActionPreference = "Stop"

function Clear-InstallerOutput([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Installer yolu dosya degil: $Path" }
        Remove-Item -LiteralPath $Path -Force
    }
}

function Clear-InstallerDirectory([string]$Path) {
    if (Test-Path -LiteralPath $Path) {
        if (-not (Test-Path -LiteralPath $Path -PathType Container)) { throw "NSIS cikti yolu klasor degil: $Path" }
        Remove-Item -LiteralPath $Path -Recurse -Force
    }
}

function Get-FreshInstaller([string]$Path, [datetime]$StartedAt) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "Tauri installer uretmedi: $Path" }
    $item = Get-Item -LiteralPath $Path
    if ($item.Length -le 0 -or $item.LastWriteTimeUtc -lt $StartedAt.AddSeconds(-2)) {
        throw "Installer bos veya bu build tarafindan uretilmemis: $Path"
    }
    return $item
}

if ($env:OS -ne "Windows_NT") { throw "Bu script yalnızca Windows'ta çalıştırılmalıdır." }

$Root  = (Resolve-Path "$PSScriptRoot\..\..").Path
$Desk  = Join-Path $Root "desktop"
$Build = Join-Path $Desk "build"

# Python otomatik tespit
Write-Host "🔍 Python tespit ediliyor..." -ForegroundColor Cyan
$PythonExe = $null

# Öncelik 1: Proje içindeki .venv
$venvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (Test-Path $venvPython) {
    $PythonExe = $venvPython
    Write-Host "✅ Proje .venv'i bulundu: $venvPython" -ForegroundColor Green
}

# Öncelik 2: Sistem Python 3.11
if (-not $PythonExe) {
    $systemPython = "C:\Users\$env:USERNAME\AppData\Local\Programs\Python\Python311\python.exe"
    if (Test-Path $systemPython) {
        $PythonExe = $systemPython
        Write-Host "✅ Sistem Python 3.11 bulundu: $systemPython" -ForegroundColor Green
    }
}

# Öncelik 3: PATH'te python komutu
if (-not $PythonExe) {
    $pythonFromPath = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonFromPath) {
        $PythonExe = $pythonFromPath.Source
        Write-Host "✅ PATH'te python bulundu: $PythonExe" -ForegroundColor Green
    }
}

if (-not $PythonExe) {
    Write-Host "❌ Python bulunamadı!" -ForegroundColor Red
    Write-Host "   Kontrol edilenler:" -ForegroundColor Red
    Write-Host "   - $venvPython" -ForegroundColor Red
    Write-Host "   - C:\Users\$env:USERNAME\AppData\Local\Programs\Python\Python311\python.exe" -ForegroundColor Red
    Write-Host "   - PATH'te python komutu" -ForegroundColor Red
    throw "Python 3.11 gerekli!"
}

# Python sürümü doğrula
Write-Host "📋 Python sürümü doğrulanıyor..." -ForegroundColor Cyan
$pythonVersion = & $PythonExe --version 2>&1
Write-Host "   $pythonVersion" -ForegroundColor Green

if (-not ($pythonVersion -match "3\.11")) {
    Write-Host "⚠️  Uyarı: Python 3.11 bekleniyor, bulunan: $pythonVersion" -ForegroundColor Yellow
}

# Diğer araçlar
foreach ($tool in "node", "corepack", "cargo") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Gerekli araç bulunamadı: $tool" }
}
$NodeVersion = (node --version).TrimStart("v")
$NodeMajor = [int]($NodeVersion.Split(".")[0])
if ($NodeMajor -lt 22) { throw "Node.js 22 veya üzeri gerekir; bulunan: $(node --version)" }

Write-Host "== 0/4 temizlik" -ForegroundColor Cyan
if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force "$Build\core", "$Build\frontend" | Out-Null

Write-Host "== 1/4 holografik arayüz (frontend) derleniyor" -ForegroundColor Cyan
Push-Location (Join-Path $Root "frontend")
corepack prepare yarn@4.0.2 --activate; if ($LASTEXITCODE) { throw "Yarn hazırlanamadı" }
corepack yarn install --immutable; if ($LASTEXITCODE) { throw "yarn install başarısız" }
corepack yarn build; if ($LASTEXITCODE) { throw "frontend derlemesi başarısız" }
Pop-Location
Copy-Item -Recurse "$Root\frontend\dist\*" "$Build\frontend\"
if (-not (Test-Path "$Build\frontend\index.html")) { throw "frontend dist/index.html bulunamadı" }

Write-Host "== 2/4 MERIS çekirdeği (Python) paketleniyor" -ForegroundColor Cyan

# Build venv'ı oluştur (burada Python yolunu açıkça kullan)
Write-Host "   Python venv oluşturuluyor..." -ForegroundColor Cyan
& $PythonExe -m venv "$Build\venv"
if ($LASTEXITCODE) { throw "Python sanal ortamı oluşturulamadı: $PythonExe" }

$BuildPython = Join-Path $Build "venv\Scripts\python.exe"
Write-Host "   Build venv Python: $BuildPython" -ForegroundColor Green

# PIP güncelle
Write-Host "   pip güncelleniyor..." -ForegroundColor Cyan
& $BuildPython -m pip install --upgrade pip 2>&1 | Out-Null
if ($LASTEXITCODE) { throw "pip güncellenemedi" }

# Bağımlılıkları yükle
Write-Host "   Python bağımlılıkları yükleniyor..." -ForegroundColor Cyan
& $BuildPython -m pip install -r "$Desk\core\requirements-desktop.txt" 'pyinstaller>=6.10' 2>&1 | Select-Object -Last 5
if ($LASTEXITCODE) { throw "Python bağımlılıkları kurulamadı" }

# PyInstaller'ı çalıştır
Write-Host "   PyInstaller çalıştırılıyor..." -ForegroundColor Cyan
Write-Host "   Spec: $Desk\core\jarvis-core.spec" -ForegroundColor Cyan
& $BuildPython -m PyInstaller --noconfirm --distpath "$Build\pyi-dist" --workpath "$Build\pyi-work" "$Desk\core\jarvis-core.spec" 2>&1 | Select-Object -Last 10
if ($LASTEXITCODE) { throw "PyInstaller başarısız (exit code: $LASTEXITCODE)" }

Write-Host "   PyInstaller tamamlandı!" -ForegroundColor Green

# Kontrol et
if (-not (Test-Path "$Build\pyi-dist\jarvis-core\jarvis-core.exe")) { 
    throw "PyInstaller jarvis-core.exe üretmedi: $Build\pyi-dist\jarvis-core"
}

Write-Host "   jarvis-core.exe bulundu!" -ForegroundColor Green
Copy-Item -Recurse "$Build\pyi-dist\jarvis-core\*" "$Build\core\"
if (-not (Test-Path "$Build\core\jarvis-core.exe")) { throw "PyInstaller jarvis-core.exe kopyalanamadı" }

Write-Host "== 3/4 SQLite ve yerel dosya verisi hazır" -ForegroundColor Cyan
Write-Host "== 4/4 Windows kurulum dosyası (Tauri) oluşturuluyor" -ForegroundColor Cyan
Push-Location $Desk
corepack prepare yarn@4.0.2 --activate; if ($LASTEXITCODE) { throw "Yarn hazırlanamadı" }
corepack yarn install --immutable; if ($LASTEXITCODE) { throw "Tauri CLI kurulamadı" }
$TauriConfig = Get-Content -Raw (Join-Path $Desk "src-tauri\tauri.conf.json") | ConvertFrom-Json
$NsisDir = Join-Path $Desk "src-tauri\target\release\bundle\nsis"
$InstallerPath = Join-Path $NsisDir "$($TauriConfig.productName)_$($TauriConfig.version)_x64-setup.exe"
$BuildStartedAt = [datetime]::UtcNow
Clear-InstallerDirectory $NsisDir
corepack yarn tauri build; if ($LASTEXITCODE) { throw "Tauri derlemesi başarısız" }
Pop-Location

$Installer = Get-FreshInstaller $InstallerPath $BuildStartedAt
Write-Host "EXE: $Build\core\jarvis-core.exe" -ForegroundColor Green
Write-Host "Installer: $($Installer.FullName)" -ForegroundColor Green

# ✅ Build başarısı raporu
Write-Host ""
Write-Host "════════════════════════════════════════" -ForegroundColor Green
Write-Host "✅ BUILD BAŞARILI!" -ForegroundColor Green
Write-Host "════════════════════════════════════════" -ForegroundColor Green
Write-Host ""

# Detaylı rapor
$coreExe = Get-Item "$Build\core\jarvis-core.exe" -ErrorAction SilentlyContinue
$setupExe = Get-Item $InstallerPath -ErrorAction SilentlyContinue

Write-Host "📋 BUILD RAPORU:" -ForegroundColor Cyan
Write-Host "  Python: $PythonExe" -ForegroundColor Green
Write-Host "  Versiyon: $(& $PythonExe --version)" -ForegroundColor Green
Write-Host ""
Write-Host "  jarvis-core.exe:" -ForegroundColor Green
if ($coreExe) {
    Write-Host "    Boyut: $([math]::Round($coreExe.Length / 1MB, 1)) MB"
    Write-Host "    Yol: $($coreExe.FullName)"
    Write-Host "    Oluşturan: PyInstaller"
} else {
    Write-Host "    ❌ Dosya bulunamadı"
}

Write-Host ""
Write-Host "  Setup.exe (Installer):" -ForegroundColor Green
if ($setupExe) {
    $checksum = (Get-FileHash -LiteralPath $setupExe.FullName -Algorithm SHA256).Hash
    Write-Host "    Boyut: $([math]::Round($setupExe.Length / 1MB, 1)) MB"
    Write-Host "    Yol: $($setupExe.FullName)"
    Write-Host "    SHA-256: $checksum"
    Write-Host "    Oluşturan: Tauri + NSIS"
} else {
    Write-Host "    ❌ Dosya bulunamadı"
}

Write-Host ""
Write-Host "════════════════════════════════════════" -ForegroundColor Green
Write-Host "✅ Sonraki adım: GitHub Release v0.3.0" -ForegroundColor Green
Write-Host "════════════════════════════════════════" -ForegroundColor Green
