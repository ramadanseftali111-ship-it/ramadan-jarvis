# App Hub güvenlik doğrulama raporu — 2026-11-06

Kapsam: SSRF, webhook imzası, operatör yetkisi, Windows ajanı URL açma. Yeni özellik eklenmedi.
Canlı betik: `/app/test_reports/security_verify_live.py` → sonuçlar `/app/test_reports/security_live_results.json`
Otomatik paket: `backend/tests/` (71 test; `test_hub_security.py` +4 yeni regresyon testi).

## Sonuç
- Canlı: 170/170 kontrol geçti (son çalıştırma, düzeltmelerden sonra).
- Otomatik: 71/71 geçti.
- Denetimde 2 gerçek açık bulundu ve kapatıldı:
  1. **Bulut tarayıcısında yönlendirmeyle SSRF (kritik):** genel bir site → 302 → `http://127.0.0.1:8001/api/meta` iç API yanıtını okudu.
     Sebep: Playwright `page.route`, Chromium'un kendisinin izlediği yönlendirme adımlarını görmüyor. Düzeltme: `netguard.GuardProxy`
     (Chromium'un her bağlantısı loopback dahil bu yerel proxy'den geçer; hedef denetlenir ve sabitlenen genel IP'ye bağlanır; Chromium DNS çözmez).
  2. **Webhook tekrar yarışı (orta):** aynı imzalı istek 8 kez eşzamanlı gönderilince 2 kez işlendi. Düzeltme: `hub_webhook_seen` benzersiz anahtar + 24 sa TTL (atomik).
- Ek: test paketindeki eski `tscheck-*` testleri oluşturdukları hesapları silmiyor; 2'si yönetici olmak üzere 10 artık test hesabı silindi.

## Kalan riskler (özet)
- Webhook tekrarı yalnızca 24 sa içinde ve gövde özetiyle engelleniyor; zaman damgası/teslimat kimliği (X-Shopify-Webhook-Id, X-WC-Webhook-Delivery-ID) kontrolü yok.
- Windows ajanı gerçek Windows üzerinde değil, Linux pod'unda aynı istemci koduyla çalıştırıldı; Windows'a özgü yol biçimleri (UNC `\\sunucu\pay`, `C:` sürücü göreli yollar, sembolik bağlantılar) gerçek PC'de sınanmalı.
- Ajan tarafında izinli bir alan adı iç IP'ye çözülürse (ör. kendi DNS kaydınız) ajan bunu engellemez; izin listesi asıl koruma.
- Kayıt kodu `-` ile başlarsa belgelenen `--code KOD` komutu çalışmaz; `--code=KOD` kullanılmalı (kullanılabilirlik).
- Playwright zaman aşımı hataları `ConnectorError`'a sarılmıyor (güvenlik dışı, hata mesajı kalitesi).
- NAT64 (`64:ff9b::/96`) engelli; ağda NAT64 yoksa etkisiz, varsa doğru davranış.

---
## 2. tur — kalan risklerin kapatılması (aynı gün)
Sonuç: canlı 212/212, otomatik 83/83, tip kontrolü temiz.

Kapatılanlar
- Windows ajanı: izin listesi NetGuard'ı atlatamaz. DNS yanıtı (her çözümlemede), her yönlendirme adımı (genel + izinli olmalı),
  sayfa içi istekler ve WebSocket ajan GuardProxy'sinden geçer. Adres varsayılan tarayıcıda değil, JARVIS korumalı penceresinde açılır; Playwright yoksa açılmaz.
  Kanıt: isabet sayan yerel servis → korumalı pencere 0 isabet, korumasız kontrol 4 isabet.
- Webhook: olay kimliği + zaman damgası (platform bazında), eski / gelecek / kimliksiz olaylar reddedilir; tekrarlar 7 gün atomik olarak tutulur.
  Özel site/REST imzası zaman ve olay kimliğini de kapsar (eski gövde-imza şeması artık kabul edilmez).
- Test temizliği: pytest oturumu ve canlı betik yalnızca kendi oluşturduğu, test adlı kayıtları siler; gerçek hesaplar ad ve tarih ile iki kez korunur.
  Bir kerelik: önceki oturumlardan kalan 5 test ajanı (2'si iptal edilmemiş, belirteci geçerli) ve 75 Windows test görevi silindi.
- HUB_NETGUARD_TEST_ALLOW: yalnızca çalışan bir pytest testinde etkili; sunulan uygulama tanımlı olsa bile yok sayar (fail-closed), açılışta hata kaydı düşer.
- Yeni: GET /api/hub/security-check (yönetici) — test muafiyeti, tarayıcı motoru, platform bazında webhook anahtar durumu.
- Ajan: ADS / aygıt / ham yollar reddedilir; listeleme bağlantı hedefini göstermez; panel.read da GuardProxy arkasında; `--code=` belgesi düzeltildi.

Kalanlar
- Shopify: X-Shopify-Triggered-At ve Webhook-Id imzalı değil; 7 günden eski bir gövde, başlıklar taze yazılarak tekrar edilebilir
  (önce geçerli imzalı gövdenin ele geçirilmesi gerekir). WooCommerce yalnızca order/product/customer/coupon gövdelerinde imzalı tarih taşır.
- Sert bağlantılar (hard link) ve okuma anındaki junction değişimi (yarış) yol düzeyinde ayırt edilemez.
- Windows'a özgü maddeler gerçek Windows'ta çalıştırılmadı (memory/WINDOWS_AGENT_TEST_PLAN.md).
- Üretim: uygulama yayında olmadığı / üretim ortamı okunamadığı için HUB_NETGUARD_TEST_ALLOW, Chromium ve webhook anahtarları üretimde doğrulanmadı.
