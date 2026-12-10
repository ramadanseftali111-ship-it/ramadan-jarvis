# RAMADAN J.A.R.V.I.S. — Windows masaüstü uygulaması (Electron)

`JARVIS-Setup-<sürüm>.exe` → kurulum: `%LOCALAPPDATA%\Programs\JARVIS` (yönetici izni gerekmez), masaüstü + Başlat menüsü
kısayolu (JARVIS ikonu), Ayarlar › Uygulamalar'da kaldırıcı. Pencere JARVIS sunucusunu tarayıcı olmadan açar; yapay zekâ,
hafıza ve veriler sunucudadır. Yerel veriler (sunucu adresi, oturum) `%APPDATA%\JARVIS` — kurulum/güncelleme/kaldırma dokunmaz.

## Derleme (Linux veya WSL; Windows gerekmez)
```
sudo apt install nsis p7zip-full unzip osslsigncode
cd desktop/electron && yarn install && bash scripts/build-win.sh
```
Derleme **hiçbir şeyi yayınlamaz**. Çıktı:
- `dist/JARVIS-Setup-<sürüm>.exe` (git dışında; eski sürümler yanında kalır)
- `releases/<sürüm>/release.json` (aday bildirim) ve `releases/<sürüm>/JARVIS-Setup-<sürüm>.exe.sha256`
Electron Windows paketi resmî SHA256SUMS ile doğrulanır; ikon + sürüm bilgisi `scripts/pe-resources.mjs` ile gömülür.
Kontrol: `node scripts/pe-resources.mjs check build/win-unpacked/JARVIS.exe assets/icon.ico` · Testler: `yarn test`.

**Kod imzalama (isteğe bağlı):** `CODESIGN_PFX=sertifika.pfx CODESIGN_PFX_PASSWORD=... bash scripts/build-win.sh`
→ `JARVIS.exe`, `Kaldir.exe` ve kurulum dosyası SHA-256 + DigiCert zaman damgasıyla imzalanır (`scripts/sign-file.sh`).
Sertifika yoksa derleme imzasız olur.

## Sürüm arşivi ve yayınlama
- `releases/<sürüm>/` her sürümün kalıcı kaydı: `release.json`, `.sha256`, `SECURITY.md` (doğrulama raporu).
- Yayınlama ayrı ve kilitli adım: `bash scripts/publish-release.sh <sürüm>` yalnızca `SECURITY.md` ilk satırı
  `Durum: DOĞRULANDI` ise ve diskteki `.exe` doğrulanan SHA-256 ile aynıysa `release.json`'u günceller.
- `release.json` (kök) = yayınlanmış sürüm; `GET /api/desktop/version` bunu verir. `GET /api/desktop/releases/<sürüm>`
  yalnızca yayınlanmış sürümlerin kaydını verir (Hakkında penceresi kullanır); yayınlanmamış aday 404 döner.
- GitHub (gizli depo) yalnızca arşiv içindir; güncellemeler JARVIS sunucusundan iner (`download_url` boş kalır).

## Hakkında penceresi
Menü › JARVIS › **Hakkında**: sürüm, sunucu, bu sürümün resmî kurulum SHA-256'sı (sunucudan; kayıt yoksa
"Doğrulanamadı"), **SHA-256'yı kopyala** ve **Dosyayı doğrula…** (seçilen `JARVIS-Setup-*.exe` dosyasının
SHA-256'sını hesaplar, resmî değerle karşılaştırır: ✓ birebir aynı / ✗ eşleşmiyor).

## Güncelleme sistemi
- Menü › JARVIS › **Güncellemeleri Kontrol Et** (ve açılıştan 15 sn sonra sessiz denetim → Windows bildirimi).
- Kaynak: `GET <sunucu>/api/desktop/version` (backend/routers/desktop_release.py → bu klasördeki `release.json`).
  Emergent'te yeni sürüm yayınlamak = yeni `release.json` + kurulum dosyası → kurulu uygulamalar algılar.
- **Güncelle**: dosya yalnızca HTTPS ile sunucudan veya GitHub Releases alan adlarından iner (her yönlendirme denetlenir),
  boyut + SHA-256 bildirimle birebir eşleşmezse silinir. Sonra `/S /UPDATE` ile sessiz kurulur, JARVIS yeniden açılır.
- Otomatik yol başarısızsa **güvenli elle güncelleme**: indirme sayfası açılır, beklenen SHA-256 ve
  `Get-FileHash` komutu gösterilir.
- Arayüz/özellik güncellemeleri sunucudan geldiği için çoğu güncelleme yeniden kurulum gerektirmez.

## Yeni sürüm yayınlama
1. `package.json` → `version` ve `jarvis.releaseNotes`; `bash scripts/build-win.sh`.
2. Doğrula (ClamAV/VirusTotal, SHA-256, kaynak karşılaştırması), `releases/<sürüm>/SECURITY.md` yaz.
3. `bash scripts/publish-release.sh <sürüm>`, ardından projeyi Emergent'te yayınlayın.
4. İsteğe bağlı: GitHub `v<sürüm>` Release'ine `.exe`, `.sha256`, `release.json`, `SECURITY.md` yükleyin.

## Bilinen sınırlar
- Kod imzası yok (altyapı hazır, sertifika bekleniyor): Windows SmartScreen ilk açılışta "Bilinmeyen yayımcı" uyarısı gösterir (Ek bilgi › Yine de çalıştır).
  Kalıcı çözüm: bir kod imzalama sertifikası (EV/OV) ile `JARVIS.exe` ve kurulum dosyasını imzalamak.
- Eski Tauri/yerel çekirdek iskeleti (`desktop/src-tauri`, `desktop/core`) korunmuştur; bu paket ondan bağımsızdır.
