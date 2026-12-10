# RAMADAN J.A.R.V.I.S. İlk Teslimat Planı

## What it is, in two lines
Referans görselin yerleşimini, renklerini, neon ışıklarını, robot merkezini ve sinematik panel dilini koruyan ilk RAMADAN J.A.R.V.I.S. kontrol merkezi.
Bu teslimat, gerçek ticari işlem yapmadan merkezi backend, görevler, sistem durumu, işlem geçmişi, güvenli onay akışı, plugin altyapısı ve Windows Agent bağlantı temelini hazırlar.

## Who it's for
RAMADAN J.A.R.V.I.S. projesinin sahibi ve sonraki aşamalarda gerçek Windows Agent, Firebase ve e-ticaret bağlantılarını onaylayacak kullanıcı için.
Demo verilerinin gerçek bağlantı olmadığını açıkça görebilecek; görev, bağlantı ve audit durumlarını tek panelden izleyecek.

## Core features and experience
- Referans görsele sadık ana panel: sol navigasyon, merkezde robot/kimlik alanı, sistem durumu, günlük özet, aktif görevler, son işlemler, cihaz durumu ve hızlı işlemler.
- Gerçek sistem bağlantısı izlenimi vermeyen etiketli demo/mock içerik; bağlantı durumlarında demo ve gerçek durum ayrımı.
- Görev oluşturma, listeleme, durum güncelleme ve tamamlanma akışı.
- Sistem bileşenleri ve Windows Agent için kayıt, heartbeat, son görülme zamanı ve online/offline göstergesi.
- Güvenli eylem sözleşmesi: eylem türü, hedef, risk seviyesi, süre, idempotency ve kullanıcı onayı durumları.
- İşlem geçmişi/audit görünümü; onaysız veya gerçek sipariş değiştiren işlem çalıştırılmayacak.
- Plugin Registry için yetenek, sürüm, izin ve bağlantı durumu temeli; gerçek üçüncü taraf plugin bağlantıları sonraki aşamaya bırakılacak.
- İlk teslimatta kurulabilir Windows uygulaması, Firebase bağlantısı, telefon servisi, gerçek AI çağrısı ve gerçek e-ticaret yazma işlemi bulunmayacak.

## Phase 1: what gets built now
- Referans tasarıma sadık, çalışır ve responsive kontrol paneli.
- Backend’de görev, sistem durumu, işlem geçmişi, Windows Agent kayıt/heartbeat ve güvenli action/approval altyapısı.
- Frontend’de bu API’leri kullanan görev, durum, audit ve agent izleme panelleri; demo içerikler açıkça mock olarak gösterilecek.
- Plugin Registry’nin ileride gerçek bağlayıcılarla genişletilebilecek kayıt ve yetenek modeli.
- Her ana modül ayrı doğrulanacak; test edilmemiş veya gerçek entegrasyonu olmayan özellik tamamlanmış gibi sunulmayacak.
- Aşama sonunda yapılanlar, test sonuçları, bilinen eksikler ve gerçek Windows Companion/Firebase/e-ticaret bağlantısına geçmeden önce gereken onay noktaları raporlanacak; bu rapordan sonra geliştirme durdurulacak.