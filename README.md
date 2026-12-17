# MERIS

Windows masaüstü yapay zekâ asistanı. Tauri 2 kabuğu + yerel FastAPI/SQLite çekirdeği; veriler cihazda kalır.

## Windows için İndir

[![Windows için İndir](https://img.shields.io/badge/Windows-İndir-blue?logo=windows)](https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/releases/latest)

- Son sürüm: [Releases sayfası](https://github.com/ramadanseftali111-ship-it/ramadan-jarvis/releases/latest)
- Doğrudan kurulum dosyası: `RAMADAN.JARVIS_x64-setup.exe` (yukarıdaki sayfada)
- Kurulum yönetici hakkı gerektirmez (kullanıcı bazlı kurulum), masaüstü kısayolu oluşturulur

## Veri Konumu

- Uygulama verileri: `%LOCALAPPDATA%\com.ramadan.jarvis`
- Kurulum: `%LOCALAPPDATA%\MERIS`

## Geliştirme

- Backend: `backend/` (FastAPI + SQLite)
- Arayüz: `frontend/` (React + Vite)
- Masaüstü kabuğu: `desktop/` (Tauri 2 + PyInstaller çekirdeği)
- Windows derlemesi: `desktop/scripts/build-windows.ps1`

## Otomatik Güncelleme

Uygulama, imzalı güncelleme paketlerini GitHub Releases üzerinden denetler (`plugins.updater` → `latest.json`).
