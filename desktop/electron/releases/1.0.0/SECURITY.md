Durum: DOĞRULANDI (imzasız; Microsoft Defender bu ortamda çalıştırılamadı, ClamAV temiz)

# JARVIS-Setup-1.0.0.exe — Güvenlik Doğrulama Raporu (2026-12-10)

Yeni kurulum dosyası üretilmedi / yayınlanmadı. İncelenen dosya: `desktop/electron/dist/JARVIS-Setup-1.0.0.exe` (84 131 003 bayt).

## 1. Zararlı yazılım taraması
- Microsoft Defender: ÇALIŞTIRILAMADI (sunucu Linux; Defender yalnızca Windows'ta / kurumsal lisansla Linux'ta çalışır).
- ClamAV 1.4.6, imza veritabanı 28207 (10 Ara 2026, 3 628 211 imza, tarama öncesi güncellendi):
  kurulum dosyası + 7-Zip ile açılan 84 iç dosya tarandı → 85 dosya, **0 enfekte**.
- VirusTotal: anahtar olmadığı için yapılmadı.

## 2-3. SHA-256
- Yeniden hesaplanan: `6e8b8c03611a1476d89a13fbcab5229c8b5dff912b81cebf14406a91bed4ec26`
- Önceden verilen değer, `.sha256` dosyası, `release.json` ve `/api/desktop/version` → hepsi aynı. EŞLEŞTİ.
- Canlı `/api/desktop/download`'dan indirilen kopya: HTTP 200, aynı boyut, aynı hash, `cmp` ile bayt bayt aynı.

## 4. Dijital imza
- Kurulum dosyası: Authenticode imzası YOK (osslsigncode: "No signature found").
- JARVIS.exe: imza YOK. Resmî electron.exe de imzasız geliyor (Electron Windows zip'i imzasız).
- Sonuç: Windows SmartScreen "Bilinmeyen yayımcı" uyarısı gösterecek. Çözüm: kod imzalama sertifikası (OV/EV) ile imzalamak.

## 5. Bütünlük ve kaynak
- Electron 33.2.1 zip SHA-256 `c325a6d9…9946` = GitHub'daki resmî SHASUMS256.txt.
- Kurulumdaki 70 Electron dosyası resmî zip ile bayt bayt aynı.
- JARVIS.exe = resmî electron.exe; 15 PE bölümünden 14'ü (kod dâhil, .text 155 MB) bayt bayt aynı, giriş noktası aynı.
  Yalnızca .rsrc farklı: ikon 4→7 boyut, sürüm bilgisi "RAMADAN J.A.R.V.I.S. 1.0.0". Kod değiştirilmedi.
- Uygulama dosyaları (main.js, updater.js, preload.js, settings.html, package.json, icon.ico) kaynak koddaki dosyalarla bayt bayt aynı (git 214f4b6).
- NSIS eklentileri (System, nsDialogs, nsExec) Debian `nsis 3.08-3+deb12u1` paketindekilerle bayt bayt aynı.
- Fazladan dosya yok; yalnızca beklenenler: NSIS eklentileri + sihirbaz görseli, Kaldir.exe, ikonlar, uygulama dosyaları.
- Kurulum yalnızca kullanıcı (HKCU) alanına yazıyor; ağdan dosya indirmiyor, yönetici izni istemiyor. Çalıştırdığı tek komut güncelleme öncesi `taskkill JARVIS.exe`.
- Uygulama kodunda tek süreç başlatma: SHA-256'sı doğrulanmış güncelleme dosyasını `/S /UPDATE` ile çalıştırmak.

## Windows'ta kullanıcı tarafından yapılacak doğrulama
```
certutil -hashfile JARVIS-Setup-1.0.0.exe SHA256
"%ProgramFiles%\Windows Defender\MpCmdRun.exe" -Scan -ScanType 3 -File "%USERPROFILE%\Downloads\JARVIS-Setup-1.0.0.exe"
```
