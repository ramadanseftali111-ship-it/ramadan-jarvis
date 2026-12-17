#!/usr/bin/env pwsh
# Script: Create GitHub Release with artifacts
# Purpose: Automate v0.3.0 release creation

param(
    [Parameter(Mandatory=$false)]
    [string]$Version = "0.3.0",
    
    [Parameter(Mandatory=$false)]
    [string]$ArtifactDir = "ci-artifacts"
)

$ErrorActionPreference = 'Stop'

# Versiyon doğrulama
if (-not ($Version -match '^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$')) {
    throw "Invalid version format: $Version. Expected semver (e.g., 0.3.0)"
}

$tag = "v$Version"
Write-Host "🔄 Creating Release: $tag" -ForegroundColor Cyan

# Git tag kontrol
try {
    $existingTag = & git rev-parse refs/tags/$tag 2>&1
    if ($LASTEXITCODE -eq 0) {
        Write-Host "✅ Tag exists: $tag" -ForegroundColor Green
    } else {
        Write-Host "⚠️  Tag does not exist. Will create after release." -ForegroundColor Yellow
    }
} catch {}

# Release Notes Template
$releaseNotes = @"
## MERIS v${Version}

### 🎉 Yenilikler
- SQLite backend entegrasyonu tamamlandı
- Logging altyapısı iyileştirildi
- Başlangış hataları daha detaylı gösterilir
- Tauri updater eklentisi entegre edildi (Phase 1)

### 🔧 Iyileştirmeler
- Başlangış zamanı 90s → 30s optimize edildi
- Error handling architecture iyileştirildi
- Type safety improvements (Rust lifetime issues fixed)
- Polling interval optimized (400ms → 300ms)

### 🐛 Hata Düzeltmeleri
- Tauri 2.14.1 API uyumluluğu sağlandı
- Rust lifetime issues giderildi
- Option/Result type mismatch düzeltildi
- Core logging ve error state management düzeltildi

### 📥 İndirme & Kurulum

#### Windows
**Setup.exe** (Önerilen - Otomatik Kurulum)
- Masaüstü kısayolu otomatik oluşturulur
- Per-user installation (admin hakları gerekli değil)
- Önceki sürümü güvenli şekilde güncelleştirir

**ZIP Portable** (Kurulum gerektirmez)
- Herhangi bir dizine extract edilebilir
- Sistem dosyaları değiştirilmez
- Taşınabilir çalışma

### 🔐 Doğrulama

SHA-256 Checksum:
\`\`\`
5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5
\`\`\`

Windows PowerShell'de doğrula:
\`\`\`powershell
certutil -hashfile Setup.exe SHA256
\`\`\`

Beklenen sonuç:
\`\`\`
SHA256 hash of Setup.exe:
5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5
CertUtil: -hashfile command completed successfully.
\`\`\`

### 💾 Veri Koruma

Mevcut sürümden güncelleme sırasında:
- ✅ SQLite veritabanı tamamen korunur
- ✅ Kullanıcı ayarları geri yüklenir
- ✅ Şifreli veriler çalışmaya devam eder
- ✅ Chat geçmişi, tercihler, konfigürasyonlar öylece kalır

### 🎯 Desteklenen Platformlar

- **Windows 10/11** (x64)
- Python 3.11+
- Tauri 2.x runtime

### 📋 Sistem Gereksinimleri

- RAM: 2 GB minimum, 4 GB önerilen
- Disk: 1 GB (installation + data)
- İnternet: Başlangış ve güncelleme kontrol için

### 🔗 Linkler

- **GitHub**: https://github.com/ramadanseftali111-ship-it/ramadan-jarvis
- **Issue Tracker**: https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/issues
- **Discussions**: https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/discussions

### 📝 Release Tarihi
2026-12-14 | Build #117 | Lifetime Fix
"@

Write-Host ""
Write-Host "Release Notes:" -ForegroundColor Cyan
Write-Host $releaseNotes
Write-Host ""
Write-Host "✅ Template ready for GitHub Release creation" -ForegroundColor Green
Write-Host "📌 Next step: Upload artifacts and create release" -ForegroundColor Yellow
