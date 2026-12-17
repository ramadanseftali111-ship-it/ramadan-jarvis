# MERIS — Windows masaüstü uygulaması

Web sürümüyle **aynı arayüz, aynı robot, aynı sunucu kodu**. Masaüstünde her şey bu bilgisayarda, yalnızca
`127.0.0.1` üzerinde çalışır; internetsiz de açılır.

```
MERIS.exe  (Tauri 2 kabuğu, WebView2)
 ├─ açılış ekranı (desktop/splash)  →  hazır olunca  http://127.0.0.1:<boş port>/
 ├─ core\jarvis-core.exe   aynı FastAPI sunucusu (JARVIS_MODE=desktop), arayüzü de o sunar
 └─ SQLite                 jarvis.sqlite3, Windows kullanıcı veri dizini
Veriler:  %LOCALAPPDATA%\com.ramadan.jarvis\{db, logs, backups, config}
```

## Kurulum dosyasını üretmek
İki yol var; ikisi de `MERIS_0.3.0_x64-setup.exe` üretir.

**A) GitHub (önerilen, bilgisayarınıza bir şey kurmadan)**
1. Projeyi GitHub'a gönderin.
2. GitHub → *Actions* → **Windows masaüstü kurulum dosyası** → *Run workflow*.
3. ~15–25 dk sonra *Artifacts* altından `ramadan-jarvis-windows-setup` dosyasını indirin.

**B) Kendi Windows bilgisayarınızda**
Gerekenler: Node 22 + Corepack, Python 3.11, Rust (rustup.rs). Sonra proje klasöründe PowerShell:
```
powershell -ExecutionPolicy Bypass -File desktop\scripts\build-windows.ps1
```
Çıktı: `desktop\src-tauri\target\release\bundle\nsis\`

## İlk açılış
1. Kurulumdan sonra uygulama açılış ekranını gösterir, çekirdek 2–5 sn içinde hazır olur.
2. **İlk kurulum paneli** çıkar: bu bilgisayarın yönetici hesabını oluşturursunuz (şifre ≥ 12 karakter).
   Bu panel yalnızca masaüstünde ve hiç yönetici yokken açılır; bir kez kullanıldıktan sonra kalıcı olarak kapanır.
3. Sonraki açılışlarda normal giriş ekranı gelir.

API anahtarlarının şifresini çözmek için `config\secrets.key` dosyasını veritabanı yedeğiyle birlikte,
güvenli bir yerde saklayın. Anahtar kaybolursa mevcut şifreli API anahtarları okunamaz.
Eski şifreli veriler için orijinal `secrets.key` dosyasını geri yükleyin veya ilk açılıştan önce orijinal
`SETTINGS_ENCRYPTION_KEY` ortam değişkenini ayarlayın. Anahtar eksik, bozuk veya verilerle uyumsuzsa
uygulama başlamaz; ayrıntılar `logs\core.log` dosyasındadır. Ortam değişkeni ve kayıtlı anahtar farklıysa
doğru anahtarı kullanarak bu uyuşmazlığı giderin; eski anahtarı yedeklemeden değiştirmeyin.

## Güvenlik (masaüstüne özel)
- Sunucu yalnızca `127.0.0.1`'i dinler; ağdaki başka cihazlar erişemez.
- `Host` başlığı yalnızca `127.0.0.1` / `localhost` olabilir (DNS-rebinding saldırısı engellenir).
- Vekil sunucu başlıkları (`X-Forwarded-*`) masaüstünde dikkate alınmaz (sahte IP ile kilit atlatılamaz).
- Pencere yalnızca açılış ekranına ve yerel çekirdeğe gidebilir; başka adreslere yönlendirme engellenir.
- Tauri komut köprüsü (IPC) hiçbir komut açmaz; arayüz sadece kendi sunucusuyla HTTP üzerinden konuşur.
- Oturum çerezleri HttpOnly + Secure + SameSite=Strict, CSRF ve rol kontrolleri web sürümüyle birebir aynı.
- Uygulama kapanınca çekirdek kapanır. SQLite
  bir Windows iş nesnesine (job object) bağlıdır, sahipsiz kalamaz.

## Bilinen sınırlar
- Kod imzalama sertifikası yok: Windows ilk açılışta "Windows kişisel bilgisayarınızı korudu" uyarısı gösterebilir
  (*Ek bilgi → Yine de çalıştır*). Sertifika yıllık ~100–400 $.
- SQLite, SQLite 3.38+ runtime gereksinimiyle AVX olmayan Windows makinelerinde de çalışır.
  Bu sürüm yerel, tek oturumlik masaüstü veritabanı olarak paketlenir.
  Farklı bir sürüm yalnızca açıkça test edilmiş ve CPU uyumluluğu doğrulanmışsa kullanılmalıdır.
- WebView2 Windows 10/11'de hazır gelir; yoksa kurulum onu otomatik indirir.

## Geliştirme (Windows gerekmeden)
```
cd frontend && yarn build && cd ..
python desktop/core/jarvis_core.py --port 8790 --data-dir /tmp/jarvis-desktop --frontend frontend/dist
```
Otomatik testler: `backend/tests/test_desktop_core.py`.
