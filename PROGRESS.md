# RAMADAN J.A.R.V.I.S. - İlerleme Kaydı

Son güncelleme: 2026-12-16

## 12 Aşamalık Program
| Aşama | Durum |
|---|---|
| 1 - Windows sağlamlaştırma | ✅ Tamam (v0.3.1 yayında) |
| 2 - Dağıtım (Win/macOS/Linux) | ⏳ Bekliyor - Windows ✅; macOS/Linux harici erişim gerektirir |
| 3 - Sunucu ve merkezi altyapı | 🔄 Devam - 6 görevden 4'ü tamam |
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
