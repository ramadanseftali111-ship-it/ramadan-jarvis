# RAMADAN J.A.R.V.I.S. – Kalıcı Release ve Otomatik Güncelleme Sistemi

**Durum**: PLAN VE ANALİZ AŞAMASI  
**Tarih**: 2026-12-14  
**Hedef**: GitHub Releases, Tauri Updater entegrasyonu ve otomasyon  

---

## I. MEVCUT DURUM ANALİZİ

### A. Proje Mimarisi

| Component | Durum | Versiyon | Notlar |
|-----------|-------|---------|--------|
| **Desktop (Tauri)** | ✅ SQLite + FastAPI | 0.3.0 | Build #117: Başarılı (04c29c58) |
| **Backend** | ✅ FastAPI + LiteLLM | - | desktop/core/jarvis_core.py |
| **Frontend** | ✅ Vite + React | - | Türkçe UI |
| **Database** | ✅ SQLite | - | Per-user, per-data-dir |
| **Installer** | ✅ NSIS | 0.3.0 | 52.7 MB Setup.exe |
| **Updater** | ✅ Tauri Plugin | v2 | Installed, needs RSA config |

### B. Git Tag Karışıklığı (ÖNEMLİ BULGU)

```
desktop-v1.0.7     (26eddef, 2026-12-12) → tauri.conf.json: 0.3.0 (MongoDB era)
desktop-v1.0.6     (359fe45, 2026-12-10) → MongoDB backend
desktop-v1.0.5     (8d922ab, 2026-12-10) → MongoDB backend
desktop-v1.0.4     (c3d4835, 2026-12-10) → MongoDB backend
desktop-v0.3.0     (37ad172, 2026-12-10) → SQLite migration start
sqlite-v0.3.0-build.78 (5f99c87, 2026-12-13) → SQLite stable
```

**Problem**: Tag adları (v1.0.x) ile conf versiyonları (0.3.0) uyuşmuyor.

### C. Backend Geçişi

**v1.0.7 (MongoDB era)**:
```rust
// main.rs - old
cmd.arg("--mongod").arg(res.join("mongodb").join(exe("mongod")))
```

**Current (SQLite era)**:
```rust
// main.rs - new
// No --mongod argument
// SQLite: data-dir/jarvis.db
```

**Sonuç**: Eski kurulu sürüm FastAPI/MongoDB başlatıyor, yeni kod SQLite bekliyor → Açılmıyor.

### D. Build #117 Doğrulama

✅ Commit: 04c29c58  
✅ Artifact: 52.7 MB Setup.exe  
✅ SHA-256: 5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5  
✅ Windows build: Başarılı  
✅ Tauri compile: Geçti (lifetime issue fixed)  

---

## II. VERSİYONLAMA STRATEJİSİ (TUTARLI)

### A. Semantic Versioning Uygulanacak

```
MAJOR.MINOR.PATCH

v0.3.0  → Current stable (SQLite era start)
v0.4.0  → Next release (new features)
v1.0.0  → Major milestone (future)
```

### B. Git Tag Format

```
Kuralı: v{MAJOR}.{MINOR}.{PATCH}

Örnekler:
  v0.3.0  → desktop-v0.3.0
  v0.4.0  → desktop-v0.4.0
  v1.0.0  → desktop-v1.0.0

Eski confusing tag'lar (v1.0.4, v1.0.5, v1.0.6, v1.0.7):
  → NOT version numbers
  → Artifact/build numbers from old workflow
  → Keep for history, mark as deprecated
```

### C. Versioning Kuralları

1. **Major (v0 → v1)**:
   - Breaking changes
   - Core architecture changes
   - Major feature releases

2. **Minor (v0.3 → v0.4)**:
   - New features
   - Non-breaking improvements
   - Performance enhancements

3. **Patch (v0.3.0 → v0.3.1)**:
   - Bug fixes
   - Security patches
   - Hotfixes

---

## III. GITHUB RELEASES SAYFASI ALTYAPISII

### A. v0.3.0 Release (Mevcut Stabil)

**Oluşturulacak**:
- Release sayfası: https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/releases/tag/v0.3.0
- Assets:
  - RAMADAN.JARVIS_0.3.0_x64-setup.exe (52.7 MB)
  - RAMADAN.JARVIS_0.3.0_x64.zip (portable)
  - SHA-256 checksum file
- Release notes: Yenilikler, iyileştirmeler, hata düzeltmeleri

### B. Release Notes Şablonu

```markdown
# RAMADAN J.A.R.V.I.S. v0.3.0

## 🎉 Yenilikler
- SQLite backend entegrasyonu tamamlandı
- Logging altyapısı iyileştirildi
- Başlangış hataları daha detaylı gösterilir

## 🔧 Iyileştirmeler
- Başlangış zamanı 90s → 30s optimize
- Error handling architecture
- Type safety improvements

## 🐛 Hata Düzeltmeleri
- Tauri 2.14.1 API uyumluluğu
- Rust lifetime issues
- Polling interval optimization

## 📥 İndirme & Kurulum

### Windows
1. **Setup.exe** (Önerilen)
   - Otomatik kurulum
   - Masaüstü kısayolu
   - Per-user install

2. **Portable ZIP**
   - Kurulum gerektirmez
   - Dizin seç ve çalıştır

### Doğrulama
```powershell
certutil -hashfile Setup.exe SHA256
```

Beklenen: `5bc0ce1433741e92148c56037af78892ba777872a2fcb890906a90151e64c7d5`

## 🔐 Güvenlik
- Dijital imza doğrulaması
- SHA-256 checksum doğrulama

## 💾 Veri Koruma
Mevcut verileri, ayarları ve veritabanı tamamen korunur.
```

### C. Release İçeriği Otomasyonu

GitHub Actions'ta:
```yaml
# Release notes from:
- tauri.conf.json (version)
- Last commit messages (sürüm arasındaki commits)
- Pre-defined template
```

---

## IV. TAURI UPDATER KONFIGÜRASYONU

### A. Mevcut Durum

```rust
// main.rs - var
.plugin(tauri_plugin_updater::Builder::new().build())
```

✅ Plugin kurulu  
❌ RSA key eksik  
❌ Manifest endpoint eksik  
❌ Update checking disabled (Phase 1)  

### B. Gerekli Şeyler

```
RSA Private Key:
  - Updater'ın indirdiği dosyaları imzalar
  - GitHub Secrets'ta saklanır
  - Public key: Uygulamaya embed edilir

RSA Public Key:
  - Uygulamada hard-coded
  - Güncelleme dosyasını doğrular

Update Manifest:
  - Version info
  - Download URL
  - SHA-256 checksum
  - Signature
  - Release notes
```

### C. RSA Key Üretim

**Yapılacak**:
```bash
# Private key oluştur (GitHub Secrets'a eklenecek)
openssl genrsa -out private.pem 2048

# Public key çıkart (Rust main.rs'e embed edilecek)
openssl rsa -in private.pem -pubout -out public.pem

# Base64 encode public key
cat public.pem | base64
```

**Sonuç**:
- Private key: GitHub Secret `TAURI_UPDATER_PRIVATE_KEY`
- Public key: main.rs'e embed edilecek

### D. tauri.conf.json Güncelleme

```json
{
  "build": {
    "frontendDist": "../splash"
  },
  "app": {
    "windows": []
  },
  "bundle": {
    "active": true,
    "targets": ["nsis"],
    "windows": {
      "webviewInstallMode": { "type": "downloadBootstrapper" },
      "nsis": {
        "installMode": "currentUser"
      }
    }
  }
}
```

**Eklenecek** (Phase 2):
```json
{
  "updater": {
    "active": true,
    "dialog": true,
    "pubkey": "-----BEGIN PUBLIC KEY-----\n...",
    "endpoints": [
      "https://releases.github.com/ramadanseftali111-ship-it/ramadan-jarvis/{{target}}/{{current_version}}"
    ]
  }
}
```

---

## V. GITHUB ACTIONS RELEASE WORKFLOW

### A. Mevcut Workflow Durumu

**desktop-windows.yml**:
- ✅ Build başarılı (artifact oluşturuyor)
- ✅ Create-release job var (workflow_dispatch only)
- ❌ DRAFT release oluşturuyor (manual publish needed)
- ❌ Otomatik publish yok
- ❌ Güncelleme manifest yok

### B. Yeni Workflow Yapısı

```yaml
name: Release Build & Publish

on:
  workflow_dispatch:
    inputs:
      version:
        description: 'Release version (e.g., v0.4.0)'
        required: true
      release_notes:
        description: 'Release notes'
        required: false

jobs:
  build-windows:
    # Build Setup.exe ve ZIP
    # SHA-256 checksum oluştur
    
  create-release:
    # GitHub Release oluştur (DRAFT)
    # Assets yükle
    
  sign-and-publish:
    # Private key ile imzala
    # Manifest oluştur
    # Release publish et
    # Manifest host'a yükle
```

### C. GitHub Secrets Gerekli

```
TAURI_UPDATER_PRIVATE_KEY
  - RSA private key (base64)
  - Updater imzaları için
  
GITHUB_TOKEN (mevcut)
  - Release oluşturma
  - Artifact yükleme
```

---

## VI. GÜNCELLEME AKIŞI (End-to-End)

```
┌─────────────────────────────────────────────────┐
│ 1. Kullanıcı Uygulamayı Açıyor (v0.3.0)        │
└──────────────────┬──────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 2. Boot Screen → Updater Kontrol                │
│    - Current: v0.3.0                            │
│    - API: Manifest endpoint'ı sorgula            │
└──────────────────┬──────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 3. Yeni Sürüm Bulundu (v0.4.0)                  │
│    - Yenilikler                                 │
│    - Boyut: X MB                                │
│    - SHA-256: ...                               │
└──────────────────┬──────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 4. Kullanıcıya Bildirim                         │
│    ┌──────────────────────────────────────────┐ │
│    │ Yeni sürüm bulundu!                      │ │
│    │                                           │ │
│    │ Mevcut: v0.3.0  →  Yeni: v0.4.0         │ │
│    │                                           │ │
│    │ [Şimdi Güncelle]  [Daha Sonra]          │ │
│    └──────────────────────────────────────────┘ │
└──────────────────┬──────────────────────────────┘
                   │
         (Kullanıcı: Şimdi Güncelle)
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 5. Yeni Sürüm İndirilir                         │
│    - Setup.exe download                         │
│    - %TEMP%'e kaydedilir                        │
│    - SHA-256 doğrulanır                         │
│    - RSA imzası doğrulanır                      │
└──────────────────┬──────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 6. Mevcut Uygulamayı Kapat                      │
│    - SQLite transactions commit                 │
│    - Veri güvenli kapatılır                     │
│    - Core process graceful shutdown             │
└──────────────────┬──────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 7. Setup.exe Çalıştır                           │
│    - Eski sürümü upgrade                        │
│    - Veriler korunur (installation path)        │
│    - Ayarlar korunur (registry/config)          │
└──────────────────┬──────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 8. Yeni Sürüm Başlatıldı (v0.4.0)              │
│    - SQLite veritabanı açılır                   │
│    - Mevcut veriler gösterilir                  │
│    - Ayarlar geri yüklenir                      │
└──────────────────┬──────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────┐
│ 9. Güncelleme Başarılı! ✅                      │
│    - Yeni özellikler hazır                      │
│    - Veri kaybı: 0                              │
│    - Ayarlar: Intact                            │
└─────────────────────────────────────────────────┘
```

---

## VII. DESKTOP UI - SETTINGS PANELI

### A. Yeni Ayarlar Sayfası

```
Ayarlar > Güncelleme
├─ Güncellemeleri Kontrol Et (button)
├─ Mevcut Sürüm: v0.3.0
├─ Son Sürüm: (kontrol sonucu)
├─ Otomatik Güncelleme (toggle)
│  └─ Interval: Her gün / Haftada bir / Asla
├─ Yenilikler Tarihçesi (list)
│  ├─ v0.4.0 (2026-12-15)
│  ├─ v0.3.0 (2026-12-14)
│  └─ v0.2.0 (2026-12-13)
└─ Daha Fazla Bilgi
   └─ GitHub Releases
```

### B. Güncelleme Bildirimi

```
Boot Screen:
┌────────────────────────────────────────┐
│                                         │
│    RAMADAN J.A.R.V.I.S. v0.3.0        │
│                                         │
│    Yeni sürüm bulundu!                  │
│                                         │
│    Mevcut: v0.3.0                       │
│    Yeni:    v0.4.0 (28 MB)             │
│                                         │
│    Yenilikler:                          │
│    ✓ Yeni özellik A                     │
│    ✓ Hata düzeltimi B                   │
│                                         │
│    [Şimdi Güncelle]  [Daha Sonra]      │
│                                         │
└────────────────────────────────────────┘
```

### C. Frontend Entegrasyon

```typescript
// Settings.tsx
const [currentVersion, setCurrentVersion] = useState('0.3.0');
const [latestVersion, setLatestVersion] = useState(null);
const [updateStatus, setUpdateStatus] = useState(null);

async function checkUpdates() {
  try {
    const response = await fetch('http://127.0.0.1:{port}/api/meta');
    const meta = await response.json();
    // Check for new version via Tauri IPC
    setLatestVersion(meta.latest_version);
  } catch (error) {
    console.error('Update check failed:', error);
  }
}

async function installUpdate() {
  // Tauri updater command
  await invoke('plugin:updater|install_update');
}
```

---

## VIII. TEST SENARYOLARI

### A. Temel Testler

```
1. ✅ Mevcut sürüm (v0.3.0) açılıyor
   - Desktop kısayolu double-click
   - Boot screen görünüyor
   - SQLite backend başlıyor
   - Frontend UI açılıyor
   - Mevcut verileri gösteriyor

2. ✅ Güncelleme kontrolü (internet yok)
   - Hata mesajı gösterilir
   - Uygulama normal açılır
   - Hiçbir force update yok

3. ✅ Güncelleme kontrolü (yeni sürüm var)
   - Bildirim gösterilir
   - Sürüm numaraları doğru
   - Yenilikler listesi gösterilir

4. ✅ Güncelleme kurulumu
   - Setup.exe indirilir
   - SHA-256 doğrulanır
   - RSA imzası doğrulanır
   - Setup.exe çalışır
   - Yeni sürüm başlar
   - Eski veriler korunur

5. ✅ Güncelleme başarısız
   - Geri dönüş mekanizması
   - Eski sürüm çalışır
   - Veri integritysi

6. ✅ Veri Koruma
   - SQLite veritabanı intact
   - Ayarlar geri yüklenir
   - Şifreli veriler çalışır
```

### B. Integrasyon Testleri

```
7. ✅ v0.3.0 → v0.4.0 (eski sürümden yeni sürüme)
   - Clean install v0.3.0
   - Veri oluştur (chat history, settings)
   - Check updates → v0.4.0 bulunur
   - Güncelle
   - Yeni sürüm açılır
   - Eski veriler gösterilir

8. ✅ Release sayfası
   - GitHub Releases erişilebilir
   - Tüm sürümler görünür
   - Her sürümde checksum
   - Download linkler çalışır

9. ✅ GitHub Actions
   - Push → auto build
   - Artifact oluşturulur
   - Release draft oluşturulur
   - Manual publish needed
```

---

## IX. MUTLAKA KARŞILANACAK ŞARTLAR

### A. Güvenlik

- [ ] RSA key base64 encoded
- [ ] Private key ONLY GitHub Secrets
- [ ] Public key main.rs'e embed
- [ ] SHA-256 checksum verification
- [ ] Dijital imza doğrulaması
- [ ] HTTPS endpoints only
- [ ] No hardcoded API keys in code

### B. Veri Koruma

- [ ] SQLite veritabanı upgrade-safe
- [ ] Encryption key preserved
- [ ] User settings migrated
- [ ] No data loss in updates
- [ ] Rollback capability

### C. Release Management

- [ ] Semantic versioning tutarlı
- [ ] Git tag'ları version ile match
- [ ] Release notes otomatik
- [ ] Checksum her release'te
- [ ] Eski sürümler archive
- [ ] No manual Release creation (workflow otomatik)

### D. Kullanıcı Deneyimi

- [ ] Turkish UI (Türkçe)
- [ ] Clear error messages
- [ ] No forced updates
- [ ] User can defer update
- [ ] Update progress shown
- [ ] Rollback on failure

---

## X. YAPILACAKLAR (SEQUENTIAL)

### FAZA 1: Foundation (Mevcut)
- [x] Build #117 başarısını doğrula
- [x] Versioning stratejisini tanımla
- [x] Tag geçmişini analiz et
- [ ] v0.3.0 Release oluştur (artifact'ı ile)

### FAZA 2: Automation
- [ ] GitHub Actions release workflow yaz
- [ ] RSA key üret ve GitHub Secrets'a ekle
- [ ] Release notes template'i oluştur
- [ ] Manifest endpoint'ini hazırla

### FAZA 3: Updater Integration
- [ ] tauri.conf.json güncelle
- [ ] main.rs'e public key embed
- [ ] Tauri updater'ı enable et
- [ ] Update check logic ekle

### FAZA 4: UI & UX
- [ ] Settings paneli ekle
- [ ] Güncelleme bildirimi dizayn et
- [ ] Update progress screen
- [ ] Türkçe metin'ler

### FAZA 5: Testing
- [ ] Manual test senaryoları çalıştır
- [ ] v0.3.0 → v0.4.0 upgrade test
- [ ] Rollback test
- [ ] Data integrity test

---

## XI. GEREKLI SECRETS & KEYS

```
GitHub Secrets (Gerekli):
  TAURI_UPDATER_PRIVATE_KEY
    Type: RSA Private Key (base64)
    Usage: Updater imzaları
    Rotasyon: Her major version

  GITHUB_TOKEN (mevcut)
    Type: GitHub PAT
    Usage: Release creation
```

---

## XII. ÖNERİLER & NOTLAR

1. **Git Tag Temizliği**: 
   - Eski v1.0.x tag'ları silme (history için tut)
   - Yeni tag'ları semantic versioning ile başla

2. **Release Process**:
   - Manual trigger (workflow_dispatch)
   - Version input prompt
   - Build → Sign → Publish (otomatik)
   - Manual review before publish (opsiyonel)

3. **Backcompat**:
   - SQLite schema versioning
   - Config migration logic
   - Fallback for missing settings

4. **Monitoring**:
   - Update success metrics
   - User adoption tracking
   - Error reporting

---

**Sonraki Adım**: FAZA 1 başlar → v0.3.0 Release oluşturma
