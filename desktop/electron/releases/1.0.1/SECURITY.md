Durum: BEKLİYOR — VirusTotal taraması yapılmadı (API anahtarı bekleniyor). Bu sürüm YAYINLANMADI.

# JARVIS-Setup-1.0.1.exe — Güvenlik Doğrulama Raporu

| Alan | Değer |
|---|---|
| Dosya | `dist/JARVIS-Setup-1.0.1.exe` |
| Boyut | 84 111 656 bayt |
| SHA-256 | `6fac402fa78bc72e6d7c203be23abbee43f9939fab3f4f3cb6ed58b530f53641` |
| Electron | 33.2.1 (win32-x64) |
| Değişiklik | Hakkında penceresi: bu sürümün resmî SHA-256 değeri + yerel kurulum dosyasını doğrulama |

## 1. Zararlı yazılım taraması
- ClamAV 1.4.6, imza DB 28207 (3 628 211 imza): kurulum + 7-Zip ile açılan 85 iç dosya → 86 dosya, **0 enfekte**.
- Microsoft Defender: bu ortamda çalıştırılamaz (Linux).
- VirusTotal: BEKLİYOR.

## 2. SHA-256
- `sha256sum` = `releases/1.0.1/JARVIS-Setup-1.0.1.exe.sha256` = `releases/1.0.1/release.json` → EŞLEŞİYOR.

## 3. Dijital imza
- Kurulum, JARVIS.exe, Kaldir.exe: İMZASIZ (kullanıcının sertifikası yok).
- İmzalama altyapısı test edildi: geçici, güvenilmeyen kendinden imzalı test sertifikasıyla derlenen aday sürümde
  kurulum + JARVIS.exe + Kaldir.exe üçü de imzalandı; `osslsigncode verify` → "Signature verification: ok",
  DigiCert RFC 3161 zaman damgası doğrulandı. O test dosyası silindi, yerine bu imzasız sürüm derlendi.

## 4. Bütünlük ve kaynak
- Electron zip SHA-256 = GitHub resmî SHASUMS256.txt.
- 71 Electron dosyası resmî zip ile bayt bayt aynı.
- JARVIS.exe: 15 PE bölümünden 14'ü resmî electron.exe ile aynı, giriş noktası aynı; yalnızca .rsrc (ikon + sürüm) farklı.
- Uygulama dosyaları (main.js, updater.js, preload.js, settings.html, about.html, package.json) kaynakla bayt bayt aynı.
- NSIS eklentileri Debian nsis 3.08-3+deb12u1 paketiyle bayt bayt aynı. Beklenmeyen dosya yok.

## 5. Uygulama testleri
- Masaüstü güncelleme/doğrulama testleri: 11/11 geçti. Sunucu masaüstü sürüm testleri: 5/5 geçti.
- Electron öz-testi: pencere JARVIS'i açtı, menü tam; Hakkında penceresi yayınlanmamış 1.0.1 için
  "Doğrulanamadı" gösterdi (uydurma hash yok); 1.0.0 için resmî SHA-256'yı sunucudan gösterdi.
