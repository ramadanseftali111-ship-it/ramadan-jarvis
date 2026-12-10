# Builds the Windows installer: RAMADAN JARVIS_<version>_x64-setup.exe
# Requirements on the build PC: Node 20 + yarn, Python 3.11, Rust (rustup), internet for the first run.
# Usage (PowerShell, repo root):  powershell -ExecutionPolicy Bypass -File desktop\scripts\build-windows.ps1
param([string]$MongoVersion = "8.0.34")
$ErrorActionPreference = "Stop"

$Root  = (Resolve-Path "$PSScriptRoot\..\..").Path
$Desk  = Join-Path $Root "desktop"
$Build = Join-Path $Desk "build"

Write-Host "== 0/4 temizlik" -ForegroundColor Cyan
if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force "$Build\core", "$Build\mongodb", "$Build\frontend" | Out-Null

Write-Host "== 1/4 holografik arayüz (frontend) derleniyor" -ForegroundColor Cyan
Push-Location (Join-Path $Root "frontend")
rm -Force yarn.lock -ErrorAction SilentlyContinue
yarn install --mode update-lockfile --network-timeout 60000; if ($LASTEXITCODE) { throw "yarn.lock güncellemesi başarısız" }
yarn install --network-timeout 60000; if ($LASTEXITCODE) { throw "yarn install başarısız" }
yarn build; if ($LASTEXITCODE) { throw "frontend derlemesi başarısız" }
Pop-Location
Copy-Item -Recurse "$Root\frontend\dist\*" "$Build\frontend\"

Write-Host "== 2/4 JARVIS çekirdeği (Python) paketleniyor" -ForegroundColor Cyan
python -m venv "$Build\venv"
& "$Build\venv\Scripts\python.exe" -m pip install --upgrade pip | Out-Null
& "$Build\venv\Scripts\python.exe" -m pip install -r "$Desk\core\requirements-desktop.txt" "pyinstaller>=6.10,<7"
if ($LASTEXITCODE) { throw "Python bağımlılıkları kurulamadı" }
& "$Build\venv\Scripts\pyinstaller.exe" --noconfirm --distpath "$Build\pyi-dist" --workpath "$Build\pyi-work" "$Desk\core\jarvis-core.spec"
if ($LASTEXITCODE) { throw "PyInstaller başarısız" }
Copy-Item -Recurse "$Build\pyi-dist\jarvis-core\*" "$Build\core\"

Write-Host "== 3/4 MongoDB $MongoVersion indiriliyor" -ForegroundColor Cyan
$zip = "$Build\mongodb.zip"
Invoke-WebRequest "https://fastdl.mongodb.org/windows/mongodb-windows-x86_64-$MongoVersion.zip" -OutFile $zip
Expand-Archive $zip "$Build\mongo-x"
$bin = (Get-ChildItem "$Build\mongo-x" -Recurse -Filter mongod.exe | Select-Object -First 1).Directory.FullName
Copy-Item "$bin\mongod.exe" "$Build\mongodb\"
Get-ChildItem "$Build\mongo-x" -Recurse -Include "LICENSE*", "THIRD-PARTY*" | Copy-Item -Destination "$Build\mongodb\"
# app-local Visual C++ runtime so mongod runs on PCs without the redistributable (allowed by Microsoft)
foreach ($dll in "msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll") {
  $src = Join-Path $env:WINDIR "System32\$dll"
  if (Test-Path $src) { Copy-Item $src "$Build\mongodb\" }
}

Write-Host "== 4/4 Windows kurulum dosyası (Tauri) oluşturuluyor" -ForegroundColor Cyan
Push-Location $Desk
yarn install;     if ($LASTEXITCODE) { throw "Tauri CLI kurulamadı" }
yarn tauri build; if ($LASTEXITCODE) { throw "Tauri derlemesi başarısız" }
Pop-Location

Write-Host "Hazır: $Desk\src-tauri\target\release\bundle\nsis\" -ForegroundColor Green
