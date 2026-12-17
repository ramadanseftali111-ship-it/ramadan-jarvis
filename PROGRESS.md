# RAMADAN J.A.R.V.I.S. - İlerleme Kaydı

Son güncelleme: 2026-12-16

## 12 Aşamalık Program
| Aşama | Durum |
|---|---|
| 1 - Windows sağlamlaştırma | ✅ Tamam (v0.3.1 yayında) |
| 1b - Windows sürüm algılama | ✅ Gerçek sürüm "Windows 11 (build 26300)" (platform.release() yanıltıcı "10" döndürürdü) - `test_machine_os.py` |
| 1c - Canlı CPU/RAM göstergesi | ✅ `GET /machine/usage` (hafif uç) + `LiveUsage.tsx` bileşeni (4 sn yenileme, arka planda durur, hata durumunda güvenli mesaj) görev paneli başlığında. `tsc`+`vite build` ✅ · `test_machine_usage.py` ✅. Not: projede frontend test çalıştırıcısı yok (yalnızca tsc/vite doğrulaması) |
| 1d - Farklı donanımlarda temiz kurulum | ❌ Yapılamaz - başka fiziksel bilgisayar gerekir |
| 2 - Dağıtım (Win/macOS/Linux) | 🔄 Windows ✅ + indirme sayfası ✅; macOS/Linux harici erişim bekliyor |
| 3 - Sunucu ve merkezi altyapı | 🔄 5/6 görev tamam, 1 kısmi |
| 4 - Kullanıcılar / hesap sistemi | 🔄 Kısmen (çok kullanıcılı SQLite auth main'de) |
| 5 - Bağımsız JARVIS + depolama | 🔄 Kısmen |
| 6 - Cihaz bağlantısı (Win/iPhone/Android) | ⏳ Bekliyor - cihaz erişimi gerekir |
| 7 - Arayüz | 🔄 Kısmen |
| 8 - Zekâ ve tanıma | ⏳ Bekliyor - API anahtarları gerekir |
| 9 - Ajan fabrikası | ⏳ Bekliyor |
| 10 - E-ticaret / dış servisler | ⏳ Bekliyor - satıcı kimlik bilgileri gerekir |
| 11 - Otomatik güncelleme / sürüm | 🟢 Altyapı hazır (updater + imzalama) |
| 12 - Son güvenlik / tam sürüm | ⏳ Bekliyor |

## Aşama 3 - Görev Kayıtları

### Görev 1 - Sunucu yapılandırmasının son hâle getirilmesi ✅
- Tarih: 2026-12-16 · Dal: `stage3/server-config` · Temel: main `21b5e2c8`
- Yapılanlar:
  - `backend/.env.example`: tüm ortam değişkenleri belgelendi (güvenli varsayılanlar, sırsız)
  - `backend/lib/http_security.py`: `SecurityHeadersMiddleware` (nosniff, X-Frame-Options, Referrer-Policy, COOP, HSTS) - saf ASGI, akışı bozmaz
  - `backend/server.py`: middleware bağlandı; başlangıçta `production_warnings()` uyarıları loglanır
  - `backend/lib/config.py`: `production_warnings()` (insecure cookie, boş CORS, proxy kapatma)
- Test: `backend/tests/test_server_config.py` (7 yeni) + güvenlik entegrasyonu (22) = **29 test geçti**
- Bilinen sınırlar: HSTS yalnızca HTTPS arkasında etkilidir; 500 istisna yanıtları Starlette'in en dış katmanından döndüğü için başlık taşımayabilir (404/403 gibi kontrollü yanıtlar taşır)

### Görev 2 - Merkezi kullanıcı kayıt ve hesap yönetiminin tamamlanması ✅
- Tarih: 2026-12-16 · Dal: `stage3/server-config`
- Yapılanlar:
  - `auth_sqlite.set_role()`: rol değişimi + son etkin admin koruması (transaction içinde)
  - `PATCH /users/{id}` genişletildi: `role` / `disabled` / `display_name` (kendi rolünü düşürme ve kendini kapatma engelli)
  - `POST /users/{id}/password-reset`: geçici şifre + zorunlu değişim + tüm oturumların iptali
  - `PATCH /auth/me`: kullanıcı kendi görünen adını değiştirir (rol/devre dışı yalnızca admin)
  - `POST /auth/register`: `JARVIS_ALLOW_REGISTRATION` açıkken self-registration; **her zaman operator**, asla admin
- Test: `backend/tests/test_user_management.py` (7 yeni) → hepsi geçti; auth/güvenlik paketlerinde 66 test geçti (4 failed + 7 error canlı sunucu/ADMIN_USERNAME bekleyen mevcut testler - CI'da çalıştırılmıyorlar)
- Sınır: kullanıcı silme uç noktası bilinçli olarak eklenmedi (veri saklama kuralı) - devre dışı bırakma yeterli

### Görev 3 - Sunucu yedekleme, kurtarma ve izleme sistemi ✅
- Tarih: 2026-12-16 · Dal: `stage3/server-config`
- Yapılanlar:
  - `lib/backup.py`: SQLite online backup API ile bütünlük kontrollü yedek, saklama politikası (varsayılan 7), listeleme, güvenli geri yükleme (path traversal reddi + geri yükleme öncesi güvenlik kopyası)
  - `server.py`: yaşam döngüsüne periyodik yedekleme görevi (en son yedek `JARVIS_BACKUP_HOURS`'tan eskI ise, saatte bir kontrol; kapanışta temiz iptal)
  - `routers/system.py`: admin için `GET /system/backups` ve `POST /system/backups` (salt oluşturma; geri yükleme çevrimiçi yapılamaz)
  - `scripts/restore_backup.py`: çevrimdışı kurtarma aracı
  - `.env.example`: `JARVIS_BACKUP_HOURS`, `JARVIS_BACKUP_KEEP` belgelendi
- Test: `backend/tests/test_backup.py` (5 test: tutarlılık, saklama, geri yükleme, traversal reddi, zamanlama mantığı) → **5/5 geçti**; tümü geçici veritabanlarında, canlı DB'ye dokunulmadı
- Bilinen sınırlar: yedekler aynı diske yazılır (disk arızasına karşı harici kopya dağıtım ortamında alınmalı); geri yükleme yalnızca sunucu kapalıyken yapılmalıdır

### Görev 4 - Merkezi servislerin sağlık ve bağlantı takibi ✅
- Tarih: 2026-12-16 · Dal: `stage3/server-config`
- Yapılanlar:
  - `GET /api/health` (public, hafif): durum (`ok`/`degraded`), veritabanı bağlantısı (`ok`/`error`), sürüm, API sürümü, sunucu zamanı - yük dengeleyici/monitoring ve masaüstü kabuğu için hazırlık probu
  - `models/meta.py`: `HealthStatus` modeli
  - Veritabanı hatasında 200 + `degraded`/`error` döner (istisna fırlatmaz) - izleme sistemleri bunu okuyabilir
- Test: `backend/tests/test_health.py` (2 test: kimliksiz `ok`, DB hatasında `degraded`) → geçti; görev 1-4 paketleri birlikte **21 test geçti**
- Bilinen sınırlar: dış servis (sağlayıcı/API) bağlantı durumu yetkili `/api/status` yanıtındaki `external_services` alanında kalır; `/health` kasıtlı olarak yalnızca süreç+DB hazırlığını bildirir

### Görev 5 - Kullanıcı rolüne göre özellik ve izin yönetimi ✅
- Tarih: 2026-12-16 · Dal: `stage3/server-config`
- Yapılanlar:
  - `lib/permissions.py`: tek kaynak rol→özellik matrisi (`features_for`, `can`) - uç nokta düzeyindeki `require_admin/require_user` kontrolleri asıl yetkili olmaya devam eder
  - `GET /permissions`: oturum sahibinin rolü ve kullanabileceği özellikler (UI kapılaması)
  - `GET /permissions/matrix`: yalnızca admin - tüm matris
- Test: `backend/tests/test_permissions.py` (4 test: operator ⊆ admin, bilinmeyen rol boş, admin-only özellikler, API self+matrix+403) → geçti; görev 1-5 paketleri birlikte **25 test geçti**

### Görev 6 - Sunucu ile cihazlar arasında güvenli iletişim 🟡 (kısmi)
- Tarih: 2026-12-16 · Dal: `stage3/server-config`
- Yapılan: mevcut cihaz iletişimi güvenlik yüzeyi incelendi. Doğrulanan korumalar:
  - Ajan tokenları **hash'li saklanıyor** (`agents.token_hash`), kayıt kodları hash'li ve tek kullanımlık
  - Token rotasyonu ve ajan iptali (revoked) mevcut; webhook'lar HMAC + tek seferlik state ile
  - CORS açık liste, Origin doğrulaması, oturum çerezleri HttpOnly+SameSite=Strict
- Regresyon kanıtı: `tests/test_hub_security.py` → **40 test geçti**; 8 failed/10 error ortama bağlı (testler eski Linux konteyner yolunu sabit kodluyor: `FileNotFoundError: 'C:\app/desktop/agent/jarvis_agent.py'`) - değişikliklerimle ilgisiz
- Kalan: hub protokolünün uçtan uca güvenlik denetimi (rate limit, token yaşam süresi, replay koruması ayrıntıları) tamamlanmadı - **tamamlanmış olarak raporlanmıyor**
- Denetim eki (2026-12-16, salt okunur inceleme):
  - **Hız sınırlama (EKSİK):** `POST /hub/desktop/{agent_id}/claim|progress|result` uçlarında rate limit YOK (kod taraması: yalnızca login brute-force ve tanılama cooldown'u mevcut). **Öneri:** token doğrulamasından SONRA çalışan anahtarlı limiter (agent_id + İP), kayan pencere/token-bucket, `429` + `Retry-After`, env ile yapılandırılabilir; yeni bağımlılık gerekmez, geçersiz tokenlar zaten 401 ile reddedildiği için bilgi sızdırmaz.
    **DÜZELTME (2026-12-16):** uygulandı - `lib/agent_limiter.py` (kayan pencere, `JARVIS_AGENT_RATE_LIMIT`=120 / `JARVIS_AGENT_RATE_WINDOW`=60 sn), üç uçta token doğrulamasından SONRA `enforce_agent_limit()` çağrılıyor; `tests/test_agent_limiter.py` 4 test geçti (limit/dolma, pencere kayması, geçersiz yapılandırma, 429 + Retry-After + anahtar izolasyonu). Sınır: bellek içi limiter - süreç yeniden başlarsa sıfırlanır; çok süreçli dağıtımda paylaşımlı depo gerekir.
  - **Token TTL (2026-12-16: TASARIM UYGULANDI ve TEST EDİLDİ):** `agents.expires_at` migration'ı eklendi (NULL = süresiz → mevcut tokenlar etkilenmez). `_machine()` süresi dolmuş tokenı 401 ile reddeder. Yeni tokenlar (kayıt + admin rotasyonu) `JARVIS_AGENT_TOKEN_DAYS` (varsayılan 30) TTL alır. `claim` yanıtında kalan ömür eşiğin altındaysa `X-Agent-Token-Renewed` başlığıyla yeni token döner; hash atomik karşılaştır-değiştir (`renew_token`) ile güncellenir ve eski token `expires_at`'a kadar geçerli kalır (kesintisiz geçiş). Testler: `tests/test_agent_ttl.py` (eski/NULL token geçerli, süresi dolmuş red, okunamayan tarih fail-closed, yenileme penceresi, env TTL, CAS yarışı) + regresyon paketi → **42 test geçti**. Sınır: istemci yeni başlığı yok sayarsa token süresi dolunca yeniden kayıt gerekir; geçiş döneminde NULL tokenlar hiç etkilenmez.
  - **Gerçek sunucu/cihaz gerektiren testler:** hub güvenlik paketinin `/app` yolu düzeltilmiş hali, canlı sunucuda replay/rate-limit yük testleri, gerçek Windows ajanıyla uçtan uca claim/progress/result, mobil cihaz istemcileri.

### Görev 6 - Ek: İzole ajan protokolü tanılaması (Mikro Test 1-C → 6) 🟡
- Tarih: 2026-12-17 · Yalnız `%TEMP%` altında geçici Core/SQLite/ajan profili; gerçek DB, Hermes profili ve anahtarlara dokunulmadı; kaynak kod değişmedi, commit/push/merge/release yok
- PASS: geçici admin + enrollment + register; ajan `run` + heartbeat ×2 (SQLite); `desktop_online()`; görev oluşturma 201; ilk claim `running` + `desktop_agent_id`
- Normal claim döngüsü: `REQ_IN → RESP_START 200 → REQ_END`, 50–80 ms (ASGI trace)
- **Yeni bulgu (Mikro Test 6):** ajan sonucu gönderdiğinde `POST .../tasks/<id>/result` handler'ı yanıt üretmeden hata ile bitiyor (`REQ_END status=None`, 0.22 s); görev `running`/`progress=10`/`finished_at=NULL` kalıyor. Kod kanıtı: `claim_desktop_task` `started_at`'i string bırakıyor, `claim_cloud_task` datetime'a çeviriyor (satır 189); `en.finish` satır 317 `started.tzinfo` bekliyor → izole probe ile doğrulandı: `AttributeError: 'str' object has no attribute 'tzinfo'`
- İkinci claim + eş zamanlı `/api/meta`: istemciler 30 sn / 10 sn timeout ile iptal; trace'e bu istekler hiç girmedi. Sonraki tüm isteklerin durması **kanıtlanmadı**; önde gelen hipotez: hata traceback'inin boşaltılmayan stderr borusuna yazılması (test koşum artefaktı) - kök neden ilan edilmedi
- **BLOCKED:** py-spy 0.4.4 `dump --pid` iki denemede de `Failed to find python version from target process`; aynı venv Python 3.11.9 (64-bit) basit süreçte de aynı hata → araç bu ortamda Python süreçlerine bağlanamıyor (yönetici yetkisi yok; yükseltme denenmedi)
- Kalan: progress/result yaşam döngüsü, düzeltme ve yeni sürüm; gerçek macOS/Linux/Windows cihaz testleri - tamamlanmış olarak raporlanmıyor

## Aşama 2 - Dağıtım Görev Kayıtları

### İndirme sayfası ✅ (2026-12-16, dal `stage2/download-page`)
- `download/index.html`: bağımsız statik sayfa; işletim sistemi algılama (saf, test edilebilir `pickPlatform()` fonksiyonu) ve otomatik indirme seçimi
- Tarayıcı testi: `windows/macos/linux/unknown` örnekleri doğru sınıflandı; bu makinede Windows algılandı ve birincil buton v0.3.1 Setup.exe'ye yönlendirildi
- Bağlantı doğrulaması: releases, doğrudan Setup.exe, tüm sürümler → hepsi HTTP 200
- `CHANGELOG.md`: v0.3.0 ve v0.3.1 değişiklik notları

### Windows doğrudan indirme ✅
- `RAMADAN.JARVIS_0.3.1_x64-setup.exe` yayında ve HTTP 200 (v0.3.1 Release'i)

### macOS / Linux paketleri ❌ (bu makinede yapılamaz)
- macOS: Mac donanımı + Apple imzalama/notarization gerektirir
- Linux: Linux çapraz derleme ortamı (WebKitGTK bağımlılıkları) gerektirir; gerçek cihazda test edilemez
- İndirme sayfasında "Henüz yayınlanmadı" olarak dürüstçe gösteriliyor - doğrulanmış gibi sunulmuyor

### 2. aşama 7 görev değerlendirmesi (2026-12-16)
| # | Görev | Durum |
|---|---|---|
| 1 | İndirme web sayfası | ✅ Tamamlandı - `download/index.html`, tarayıcıda test edildi |
| 2 | Windows doğrudan indirme | ✅ Tamamlandı - v0.3.1 Setup.exe HTTP 200 |
| 3 | macOS paketi | ❌ Dış bağımlılık - Mac + Apple sertifikası |
| 4 | Linux paketi | ❌ Dış bağımlılık - Linux derleme ortamı |
| 5 | İşletim sistemi algılama | ✅ Tamamlandı - `pickPlatform()` 4 örnekle test edildi |
| 6 | Otomatik indirme seçimi | ✅ Tamamlandı - Windows'ta buton doğru URL'ye gidiyor |
| 7 | Sürüm geçmişi / değişiklik notları | ✅ Tamamlandı - `CHANGELOG.md` |

### Herkese açık yayın (GitHub Pages) ❌ dış bağımlılık
- API kontrolü (2026-12-16): GitHub Pages **yapılandırılmamış**
- Etkinleştirmek canlı yayına alma demektir; yetki verilmediği için yapılmadı
- Gerekli: Pages'in açılması (depo yöneticisi) ve belki alan adı - onay gerektirir

### Çapraz platform workflow - teknik plan (2026-12-16 incelemesi, HENÜZ UYGULANMADI)
İncelenen dosyalar ve bulgular:
- `desktop/src-tauri/tauri.conf.json`: `bundle.targets = ["nsis"]` → **yalnız Windows**. macOS için `app,dmg`, Linux için `deb,appimage` gerekir. Config'i platforma göre bölmek yerine CI'da `tauri build --bundles <hedef>` ile ezmek daha az riskli. `bundle.windows.*` diğer OS'lerde yok sayılır; `resources` (core/, frontend/) ve `frontendDist` platformdan bağımsız.
- `desktop/core/jarvis-core.spec`: onedir COLLECT, `name="jarvis-core"` (uzantısız) → unix'te çıktı `jarvis-core/jarvis-core`, Windows'ta `.exe`. Spec platformdan bağımsız çalışır; macOS'ta PyInstaller ikiliyi ad-hoc imzalar, gerçek Apple imzası ayrı iştir.
- `desktop/scripts/build-windows.ps1`: PowerShell ve Windows'a özgü - L133-139 `.exe` yolunu sabit kontrol ediyor → **unix'te yeniden kullanılamaz**. Workflow kendi bash adımlarını içermeli (veya script Python'a çevrilmeli - kapsam dışı).
- `frontend/package.json`: `build = tsc -b && vite build` (platformdan bağımsız).
- `desktop/package.json`: `yarn tauri` (CLI), Yarn 4.0.2.

Planlanan yeni dosya: `.github/workflows/desktop-unix.yml`
- Matris: `macos-latest` (bundles: `app,dmg`) · `ubuntu-22.04` (bundles: `deb,appimage`)
- Ortak adımlar: checkout → Node 22 + Corepack/Yarn 4.0.2 → Python 3.11 → Rust stable → frontend `yarn install --immutable && yarn build` → build venv + `pip install -r desktop/core/requirements-desktop.txt pyinstaller` → `PyInstaller --distpath desktop/build/pyi-dist --workpath desktop/build/pyi-work desktop/core/jarvis-core.spec` → `desktop/build/core` ve `desktop/build/frontend` kopyalama (`.exe` olmadan) → `yarn tauri build --bundles <hedef>` → artifact upload
- Linux'a özgü: `apt-get install libwebkit2gtk-4.1-dev libappindicator3-dev librsvg2-dev patchelf libgtk-3-dev libayatana-appindicator3-dev`
- Açık kalacaklar: Apple imzalama/notarizasyon (sertifika yok), gerçek Mac/Linux cihaz testi, macOS runner'ın gerçekten yeşil olması (CI'da kanıtlanacak)
- **Uygulama (2026-12-16):** `.github/workflows/desktop-unix.yml` oluşturuldu - YAML sözdizimi doğrulandı, matris `macos-latest`/`app,dmg` + `ubuntu-22.04`/`deb,appimage`, Unix yolları kullanılıyor. **Henüz CI'da ÇALIŞTIRILMADI ve paket üretilmedi.**
- **İlk dispatch denemesi (2026-12-16): 404** - GitHub dispatch API'si yalnızca varsayılan dalda (main) tanınan workflow'ları tetikleyebiliyor; yeni dosya yalnızca `stage2/download-page` dalında olduğu için çalıştırılamadı. Sonraki oturumun ilk işi: geçici `push` tetikleyicisi ekleyip dalda çalıştırmak (veya workflow main'e onayla alındıktan sonra dispatch etmek), sonuçları inceleyip hataları düzeltmek.
- **Run #3 (commit a3514aeb): her iki platform BAŞARILI** ✅ (macOS `app,dmg`, Linux `deb,appimage`). Düzeltmeler: apt çakışması (`libappindicator3-dev` kaldırıldı) ve Unix workflow'una imzalama env'leri eklendi - ikisi de log kanıtıyla.
- **Artifact doğrulaması (indirildi ve açıldı):** macOS artifact'ında `RAMADAN JARVIS.app` (Contents/MacOS + Resources: core, frontend, icns) ve `RAMADAN JARVIS_0.3.0_aarch64.dmg` (50.066.631 B); Linux artifact'ında `RAMADAN JARVIS_0.3.0_amd64.AppImage` (137.259.512 B) ve `RAMADAN JARVIS_0.3.0_amd64.deb` (64.464.466 B). **Dört dosya da mevcut.**
- **Doğrulanamayanlar (harici):** DMG içeriğinin bağlanması (hdiutil, macOS gerekir), AppImage çalıştırılabilirlik izni ve deb mimarisi (Linux gerekir), Apple imzalama/notarizasyon (sertifika yok - paketler imzasız). Geçici `push` tetikleyicisi hâlâ dalda - temizlik bekliyor.
