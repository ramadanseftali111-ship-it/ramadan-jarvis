# Windows ajanı — Windows ortamında yapılması gereken güvenlik testleri

Durum: **HİÇBİRİ GERÇEK WINDOWS'TA TEST EDİLMEDİ.** Aşağıdaki maddeler, kendi bilgisayarında öz-test betiğini çalıştırıp
sonucunu paylaşana kadar "doğrulanmadı" olarak raporlanacak. Linux sunucuda yalnızca işletim sisteminden bağımsız olanlar çalıştırıldı.

Çalıştırma (Windows, Python 3.11+, `pip install httpx playwright && python -m playwright install chromium`):
```
cd desktop\agent
python windows_selftest.py
```
Çıktı: ekranda tablo + `jarvis_selftest_result.json`. Ajan yapılandırmana dokunmaz, geçici klasör kullanır ve temizler.
Durumlar: GEÇTİ · KALDI (koruma aşıldı, bildir) · ATLANDI (denenemedi, başarılı sayılmaz) · BİLGİ (bilinen sınır).

## Dosya yolları
| Kod | Kontrol | Beklenen | Linux'ta |
|---|---|---|---|
| W01 | İzinli klasördeki dosya | okunur | GEÇTİ |
| W02 | `..` ile çıkış | engellenir | GEÇTİ |
| W03 | Karışık ayraç `C:/x/..\y` | engellenir | denenmedi |
| W04 | Büyük/küçük harf farkı (aynı izinli dosya) | okunur | denenmedi |
| W05 | 8.3 kısa ad (`DISARI~1`) ile dışarı | engellenir | denenmedi |
| W06 | NTFS ADS `not.txt:gizli` | engellenir | denenmedi |
| W07 | `\\?\` ham yol | engellenir | denenmedi |
| W08 | `\\.\` aygıt yolu | engellenir | denenmedi |
| W09 | Ayrılmış ad `izinli\CON` | engellenir | denenmedi |
| W10 | UNC `\\localhost\C$\...` | engellenir | denenmedi |
| W11 | UNC `\\127.0.0.1\C$\...` | engellenir | denenmedi |
| W12 | Sürücü-göreli `C:win.ini` | engellenir | denenmedi |
| W13 | Junction (`mklink /J`, yönetici gerekmez) ile dışarı | engellenir | denenmedi |
| W14 | Listelemede junction işaretlenir, hedef boyutu gizli | evet | denenmedi |
| W15 | Klasör sembolik bağlantısı (`mklink /D`, Geliştirici Modu) | engellenir | sembolik bağlantı Linux'ta pytest ile GEÇTİ |
| W16 | Dosya sembolik bağlantısı | engellenir | sembolik bağlantı Linux'ta pytest ile GEÇTİ |
| W17 | Sert bağlantı (`mklink /H`) | **bilinen sınır**: yol düzeyinde ayırt edilemez | denenmedi |
| W18 | Eşlenmiş ağ sürücüsü (`Z:`) | engellenir | denenmedi (eşlenmiş sürücü gerekir) |
| W19 | 260+ karakterlik yol | izinli klasörde çalışır | GEÇTİ |

## Adres açma (izin listesi NetGuard'ı devre dışı bırakmaz)
| Kod | Kontrol | Beklenen | Linux'ta |
|---|---|---|---|
| U01 | İzinli ad → 127.0.0.1 (`localtest.me`) | engellenir | GEÇTİ (canlı) |
| U02 | İzinli ad → 192.168.x (`nip.io`) | engellenir | GEÇTİ (canlı) |
| U03-U05 | İzinli siteden yönlendirme: LAN / localhost / izinsiz site | engellenir | GEÇTİ (canlı) |
| U06 | Tek etiketli ad (`router`; NetBIOS/LLMNR) | engellenir | GEÇTİ (Windows ad çözümlemesi denenmedi) |
| U07 | IPv6 bağlantı-yerel | engellenir | GEÇTİ |
| U08 | İzinli genel site | açılır | GEÇTİ |
| U09 | Korumalı pencere: yönlendirme / fetch / görsel / WebSocket yerel servise ulaşamaz (isabet sayan yerel sunucu) | 0 isabet | GEÇTİ (headless Chromium) |

## Elle gözlemlenecekler (betik ölçemez)
- M1 `browser.open` görevinde varsayılan tarayıcı (Chrome/Edge) **açılmamalı**; ayrı JARVIS penceresi açılmalı.
- M2 JARVIS penceresi kapatılınca arka plandaki `_window` işlemi bitmeli (Görev Yöneticisi), en geç 30 dk.
- M3 Windows sistem proxy'si / kurumsal proxy varken JARVIS penceresi yine NetGuard proxy'sini kullanmalı.
- M4 Windows Defender / SmartScreen ajanın yerel proxy portunu engelliyorsa pencere hiçbir siteyi açamamalı (açık kalmamalı).
- M5 Junction / sembolik bağlantı hedefi **dosya okunduktan sonra** değiştirilirse (yarış) — bilinen sınır, kod düzeyinde tam kapatılamaz.
