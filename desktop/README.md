# RAMADAN J.A.R.V.I.S. — Windows masaüstü uygulaması

Web sürümüyle **aynı arayüz, aynı robot, aynı sunucu kodu**. Masaüstünde her şey bu bilgisayarda, yalnızca
`127.0.0.1` üzerinde çalışır; internetsiz de açılır.

```
RAMADAN JARVIS.exe  (Tauri 2 kabuğu, WebView2)
 ├─ açılış ekranı (desktop/splash)  →  hazır olunca  http://127.0.0.1:<boş port>/
 ├─ core\jarvis-core.exe   aynı FastAPI sunucusu (JARVIS_MODE=desktop), arayüzü de o sunar
 └─ mongodb\mongod.exe     özel veritabanı, 0,25 GB önbellek (düşük donanım dostu)
Veriler:  %LOCALAPPDATA%\com.ramadan.jarvis\{db, logs, backups}
```

## Kurulum dosyasını üretmek
İki yol var; ikisi de `RAMADAN JARVIS_0.3.0_x64-setup.exe` üretir.

**A) GitHub (önerilen, bilgisayarınıza bir şey kurmadan)**
1. Projeyi GitHub'a gönderin.
2. GitHub → *Actions* → **Windows masaüstü kurulum dosyası** → *Run workflow*.
3. ~15–25 dk sonra *Artifacts* altından `ramadan-jarvis-windows-setup` dosyasını indirin.

**B) Kendi Windows bilgisayarınızda**
Gerekenler: Node 20 + yarn, Python 3.11, Rust (rustup.rs). Sonra proje klasöründe PowerShell:
```
powershell -ExecutionPolicy Bypass -File desktop\scripts\build-windows.ps1
```
Çıktı: `desktop\src-tauri\target\release\bundle\nsis\`

## İlk açılış
1. Kurulumdan sonra uygulama açılış ekranını gösterir, çekirdek 2–5 sn içinde hazır olur.
2. **İlk kurulum paneli** çıkar: bu bilgisayarın yönetici hesabını oluşturursunuz (şifre ≥ 12 karakter).
   Bu panel yalnızca masaüstünde ve hiç yönetici yokken açılır; bir kez kullanıldıktan sonra kalıcı olarak kapanır.
3. Sonraki açılışlarda normal giriş ekranı gelir.

## Güvenlik (masaüstüne özel)
- Sunucu yalnızca `127.0.0.1`'i dinler; ağdaki başka cihazlar erişemez.
- `Host` başlığı yalnızca `127.0.0.1` / `localhost` olabilir (DNS-rebinding saldırısı engellenir).
- Vekil sunucu başlıkları (`X-Forwarded-*`) masaüstünde dikkate alınmaz (sahte IP ile kilit atlatılamaz).
- Pencere yalnızca açılış ekranına ve yerel çekirdeğe gidebilir; başka adreslere yönlendirme engellenir.
- Tauri komut köprüsü (IPC) hiçbir komut açmaz; arayüz sadece kendi sunucusuyla HTTP üzerinden konuşur.
- Oturum çerezleri HttpOnly + Secure + SameSite=Strict, CSRF ve rol kontrolleri web sürümüyle birebir aynı.
- Uygulama kapanınca (veya Görev Yöneticisi'nden sonlandırılınca) çekirdek ve MongoDB da kapanır; MongoDB
  bir Windows iş nesnesine (job object) bağlıdır, sahipsiz kalamaz.

## Bilinen sınırlar
- Kod imzalama sertifikası yok: Windows ilk açılışta "Windows kişisel bilgisayarınızı korudu" uyarısı gösterebilir
  (*Ek bilgi → Yine de çalıştır*). Sertifika yıllık ~100–400 $.
- MongoDB 8.0 resmi olarak Windows 10 22H2 / Windows 11'i hedefler. Eski Windows 10 sürümlerinde sorun olursa
  `build-windows.ps1 -MongoVersion 7.0.25` ile derleyin.
- WebView2 Windows 10/11'de hazır gelir; yoksa kurulum onu otomatik indirir.

## Geliştirme (Windows gerekmeden)
```
cd frontend && yarn build && cd ..
python desktop/core/jarvis_core.py --port 8790 --data-dir /tmp/jarvis-desktop --mongod "$(which mongod)" --frontend frontend/dist
```
Otomatik testler: `backend/tests/test_desktop_core.py`.
