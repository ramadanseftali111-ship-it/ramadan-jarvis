# Python 3.11 El ile Kurulum Talimatı

**Tarih**: 2026-12-14 00:50 UTC  
**Durum**: Otomatik indir başarısız, el ile kurulum gerekli  

---

## 🔧 KURULUM ADIMLARI

### ADIM 1️⃣: Python 3.11 Downloaders

**İndir linki**: https://www.python.org/downloads/

1. Web sitesini aç
2. Sol menüde \"Downloads\" tıkla
3. \"Windows\" seç
4. \"Windows installer (64-bit)\" seç → Python 3.11 (mevcut en son)

**Dosya**: `python-3.11.x-amd64.exe` (örnek: python-3.11.10-amd64.exe)

**Kaydet**: `C:\\Users\\{kullanıcı}\\Desktop` (ya da Downloads)

---

### ADIM 2️⃣: Kurulum Çalıştır

1. İndirilen `python-3.11.x-amd64.exe` dosyasını **çift-tıkla**
2. **ÖNEMLİ**: Şu ekranı gör:

```
Install Python 3.11.x
   [ ] Add Python to PATH  ← ÇOK ÖNEMLİ!
   [ ] Install for all users
   [ ] Install launcher
   
   [Install Now]  [Customize Installation]
```

3. **Mutlaka şunu işaretle**:
   ✅ **\"Add Python to PATH\"** (çok önemli!)

4. Click: **\"Install Now\"**

---

### ADIM 3️⃣: Kurulum Tamamlanana Kadar Bekle

```
Installing Python...
#################################### 100%

✅ Setup was successful
```

Bitene kadar bekle (1-2 dakika)

---

### ADIM 4️⃣: PowerShell Yeniden Başlat

**ÖNEMLİ**: Python PATH'e eklendi ama PowerShell'i yeniden başlatmanız gerekiyor!

```
❌ YANLIŞ: Şu anda açık PowerShell'i kullan
✅ DOĞRU: Yeni PowerShell penceresi aç
```

Yeni PowerShell açın:

1. Windows Start menü
2. Ara: \"PowerShell\"
3. \"Windows PowerShell\" tıkla
4. Admin olarak çalıştır (opsiyonel ama iyi)

---

### ADIM 5️⃣: Doğrula

Yeni PowerShell'de çalıştır:

```powershell
python --version
```

**Beklenen çıktı**:
```
Python 3.11.x
```

**ÖNEMLİ**: Python 3.11 olmalı! (3.9, 3.10, 3.12 değil)

---

## ✅ Python Kurulu Olduğunu Doğruladıktan Sonra

PowerShell'de bu komutları çalıştır:

```powershell
# 1. Proje klasörüne git
cd "C:\Users\ramad\OneDrive\Belgeler\Varsayılan Proje\ramadan-jarvis"

# 2. .venv oluştur (Python'u kullanaracak)
python -m venv .venv

# 3. Build başlat (otomatik, 90 dakika)
.\desktop\scripts\build-windows.ps1
```

**Output**:
```
🔨 Build başlıyor (.venv Python ile)...
   Python: ...\\.venv\\Scripts\\python.exe
   Version: Python 3.11.x ✅
   
== Build Adım 1: venv oluştur
✅ Build venv oluşturuldu

== Build Adım 2-4: PyInstaller
✅ jarvis-core.exe oluşturuldu!

== Build Adım 5-8: Frontend & Installer
✅ Setup.exe oluşturuldu (68 MB)
✅ SHA-256: (checksum)

════════════════════════════════════════
✅ BUILD BAŞARILI!
════════════════════════════════════════
```

---

## 🆘 Sorun Çözümleri

### \"python: command not found\" hatası

**Sebep**: PowerShell PATH'i yenile olmamış

**Çözüm**: 
1. PowerShell'i **tamamen kapat**
2. Yeni PowerShell penceresi aç
3. Tekrar dene: `python --version`

---

### \"Add Python to PATH\" işaretlemeyi unutdum

**Çözüm**:

1. Control Panel → Programs → Programs and Features
2. \"Python 3.11.x\" bul
3. Sağ-tıkla → \"Modify\"
4. \"Add Python to PATH\" işaretle
5. \"Install Now\"
6. PowerShell yeniden başlat

---

### \"python --version\" yanlış versiyon gösteriyor (3.9, 3.10, 3.12 gibi)

**Sebep**: Başka Python versiyonu PATH'te öncü konumdadır

**Çözüm**:

```powershell
# Tam yolu kullan
C:\Users\ramad\AppData\Local\Programs\Python\Python311\python.exe --version

# Sonra .venv oluştur
C:\Users\ramad\AppData\Local\Programs\Python\Python311\python.exe -m venv .venv
```

---

## 📋 KURULUM BİTTİĞİNDE

```
✅ Python 3.11 kurulu
✅ PATH'te python komutu
✅ Yeni .venv oluşturulmuş
✅ Build script hazır

👉 Şu komutu çalıştır:
   .\desktop\scripts\build-windows.ps1
   
   (90 dakika, tamamen otomatik)
```

---

## ⏱️ TIMELINE

```
Şu anda (00:50):
   👉 Kullanıcı Python 3.11 kuracak (15 dakika)

01:05:
   ✅ Python kurulu
   
01:05 - 02:35 (90 dakika):
   🤖 Build script çalışıyor
   
02:35:
   ✅ Setup.exe Ready
   ✅ GitHub Release yapılabilir
```

---

## ÖNEMLİ HATIRLATMALAR

```
1. ✅ \"Add Python to PATH\" işaretle
2. ✅ PowerShell yeniden başlat (ÇOK ÖNEMLİ!)
3. ✅ Yeni PowerShell'de test et: python --version
4. ✅ 3.11 olduğunu doğrula
5. ✅ Sonra build script çalıştır
```

---

**Status**: Python 3.11 kurulum bekleniyor  
**Next**: Kurulum tamamlandıktan sonra → Build başlayacak  
**Hata varsa**: Bu dökümanı refer et  

👉 **Hazır mısın Python indirmeye?**
