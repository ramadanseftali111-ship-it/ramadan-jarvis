# Değişiklik Notları

## v0.3.1 - 2026-12-16
### Düzeltmeler
- Uygulama açılışta sessizce çökebiliyordu: updater eklentisi eksik yapılandırmayla yükleniyordu; artık yapılandırma tam ve başlangıç hatası loglanıp kullanıcıya gösteriliyor.
- Kalıcı başlangıç logları (`shell.log`) ve panik yakalama eklendi.
- Masaüstü kısayolları yinelenen kurulumlarda çoğalıyordu; artık tek kısayol kalıyor.
- `/api/meta` sürümü artık uygulama paketiyle otomatik eşleşiyor.
- Windows'ta `os.getloadavg` hatası giderildi.

### Performans
- Pakette kullanılmayan boto3/botocore kaldırıldı: Setup.exe 52,7 → 35,3 MB.
- Argon2 ve ağır modüller tembel yüklendi; çekirdek açılışı hızlandı (medyan 5,3 → 3,8 sn).
- Arayüz boştayken animasyonlar duraklatılıyor.

### Güvenlik
- Görevler kullanıcıya özel hale getirildi (migration öncesi otomatik yedek).
- Updater imzalama anahtarı yapılandırıldı; kurulum paketleri Ed25519 ile imzalı.

## v0.3.0 - 2026-12-13
- İlk SQLite tabanlı masaüstü sürümü: yerel FastAPI çekirdeği + Tauri kabuğu.
- Çok kullanıcılı hesaplar (argon2, oturumlar, roller), kişisel hafıza ve görevler.
- Windows NSIS kurulumu (kullanıcı bazlı, yönetici hakkı gerekmez).
