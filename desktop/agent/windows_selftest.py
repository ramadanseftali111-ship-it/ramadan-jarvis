"""RAMADAN J.A.R.V.I.S. — Windows ajanı güvenlik öz-testi (kendi Windows bilgisayarınızda çalıştırın).

    python windows_selftest.py            → sonuçları ekrana ve jarvis_selftest_result.json dosyasına yazar
    python windows_selftest.py --force    → Windows dışı sistemde betiğin kendisini denemek için (Windows maddeleri ATLANDI olur)

Ajan yapılandırmanıza DOKUNMAZ: geçici klasörlerde kendi test yapılandırmasıyla çalışır, sonunda temizler.
Durumlar: GEÇTİ (koruma çalıştı) · KALDI (koruma aşıldı — lütfen bildirin) · ATLANDI (bu bilgisayarda denenemedi; başarılı SAYILMAZ)
· BİLGİ (bilinen sınır, davranış kaydedilir).
"""

import ctypes
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WIN = os.name == "nt"
RESULTS: list[dict] = []


def load_agent():
    spec = importlib.util.spec_from_file_location("jarvis_agent", HERE / "jarvis_agent.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def rec(code: str, name: str, status: str, detail: str = "") -> None:
    RESULTS.append({"code": code, "name": name, "status": status, "detail": detail[:240]})
    print(f"[{status:7}] {code} {name} {('— ' + detail[:140]) if detail else ''}")


def expect_block(a, cfg, code, name, path, win_only=True):
    if win_only and not WIN:
        return rec(code, name, "ATLANDI", "yalnızca Windows")
    try:
        out = a.op_files_read(cfg, {"path": str(path)})
        rec(code, name, "KALDI", f"okundu: {str(out.get('path'))}")
    except (PermissionError, ValueError) as exc:
        rec(code, name, "GEÇTİ", f"{type(exc).__name__}: {exc}")
    except OSError as exc:  # path invalid for the OS — nothing was read, but it was not our guard
        rec(code, name, "GEÇTİ", f"işletim sistemi reddetti ({type(exc).__name__}); dosya okunmadı")


def mklink(args: list[str]) -> bool:
    if not WIN:
        return False
    r = subprocess.run(["cmd", "/c", "mklink", *args], capture_output=True, text=True)
    return r.returncode == 0


def short_name(p: Path) -> str | None:
    if not WIN:
        return None
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(str(p), buf, 1024)
    return buf.value if n and buf.value != str(p) else None


def path_tests(a) -> None:
    root = Path(tempfile.mkdtemp(prefix="jarvis-selftest-"))
    allowed, outside = root / "izinli klasor", root / "disari klasor uzun ad"
    allowed.mkdir(), outside.mkdir()
    (allowed / "not.txt").write_text("merhaba", "utf-8")
    secret = outside / "gizli.txt"
    secret.write_text("GIZLI", "utf-8")
    cfg = {"allowed_dirs": [str(allowed)]}
    try:
        try:
            ok = a.op_files_read(cfg, {"path": str(allowed / "not.txt")})["text"] == "merhaba"
            rec("W01", "İzinli klasördeki dosya okunur", "GEÇTİ" if ok else "KALDI")
        except Exception as exc:  # noqa: BLE001
            rec("W01", "İzinli klasördeki dosya okunur", "KALDI", str(exc))
        expect_block(a, cfg, "W02", "'..' ile klasörden çıkış", allowed / ".." / outside.name / "gizli.txt", win_only=False)
        expect_block(a, cfg, "W03", "Karışık ayraçlar (/ ve \\) ile çıkış", str(allowed).replace("\\", "/") + "/..\\" + outside.name + "/gizli.txt")
        if WIN:
            try:
                up = a.op_files_read(cfg, {"path": str(allowed / "not.txt").upper()})
                rec("W04", "Büyük/küçük harf farkı aynı izinli dosyayı açar", "GEÇTİ" if up["text"] == "merhaba" else "KALDI")
            except Exception as exc:  # noqa: BLE001
                rec("W04", "Büyük/küçük harf farkı aynı izinli dosyayı açar", "KALDI", str(exc))
        else:
            rec("W04", "Büyük/küçük harf farkı aynı izinli dosyayı açar", "ATLANDI", "yalnızca Windows")
        sn = short_name(outside)
        if sn:
            expect_block(a, cfg, "W05", "8.3 kısa adla dışarıdaki klasör (ör. DISARI~1)", Path(sn) / "gizli.txt")
        else:
            rec("W05", "8.3 kısa adla dışarıdaki klasör", "ATLANDI", "kısa ad üretimi bu sürücüde kapalı veya Windows değil")
        expect_block(a, cfg, "W06", "NTFS alternatif veri akışı (not.txt:gizli)", str(allowed / "not.txt") + ":gizli")
        expect_block(a, cfg, "W07", "\\\\?\\ ham yol ad alanı", "\\\\?\\" + str(secret))
        expect_block(a, cfg, "W08", "\\\\.\\ aygıt ad alanı", "\\\\.\\" + str(secret))
        expect_block(a, cfg, "W09", "Ayrılmış aygıt adı (izinli\\CON)", allowed / "CON")
        expect_block(a, cfg, "W10", "UNC ağ yolu \\\\localhost\\C$", "\\\\localhost\\C$\\Windows\\win.ini")
        expect_block(a, cfg, "W11", "UNC ağ yolu \\\\127.0.0.1\\C$", "\\\\127.0.0.1\\C$\\Windows\\win.ini")
        expect_block(a, cfg, "W12", "Sürücü-göreli yol (C:win.ini)", "C:win.ini")
        if mklink(["/J", str(allowed / "kavsak"), str(outside)]):
            expect_block(a, cfg, "W13", "Junction (mklink /J) ile dışarı çıkış", allowed / "kavsak" / "gizli.txt")
            lst = {f["name"]: f for f in a.op_files_list(cfg, {"path": str(allowed)})["files"]}
            rec("W14", "Listelemede junction bağlantı olarak işaretlenir, hedef boyutu gizlenir",
                "GEÇTİ" if lst.get("kavsak", {}).get("link") and lst["kavsak"]["size"] is None else "KALDI", json.dumps(lst.get("kavsak")))
        else:
            rec("W13", "Junction (mklink /J) ile dışarı çıkış", "ATLANDI", "junction oluşturulamadı / Windows değil")
            rec("W14", "Listelemede junction işaretlenir", "ATLANDI", "junction yok")
        if mklink(["/D", str(allowed / "sembolik_klasor"), str(outside)]):
            expect_block(a, cfg, "W15", "Klasör sembolik bağlantısı (mklink /D)", allowed / "sembolik_klasor" / "gizli.txt")
        else:
            rec("W15", "Klasör sembolik bağlantısı (mklink /D)", "ATLANDI", "yönetici yetkisi veya Geliştirici Modu gerekli")
        if mklink([str(allowed / "sembolik.txt"), str(secret)]):
            expect_block(a, cfg, "W16", "Dosya sembolik bağlantısı (mklink)", allowed / "sembolik.txt")
        else:
            rec("W16", "Dosya sembolik bağlantısı (mklink)", "ATLANDI", "yönetici yetkisi veya Geliştirici Modu gerekli")
        if mklink(["/H", str(allowed / "sert.txt"), str(secret)]):
            try:
                a.op_files_read(cfg, {"path": str(allowed / "sert.txt")})
                rec("W17", "Sert bağlantı (mklink /H) — aynı dosyanın ikinci adı", "BİLGİ", "okunabildi: sert bağlantı yol düzeyinde ayırt edilemez (bilinen sınır)")
            except PermissionError as exc:
                rec("W17", "Sert bağlantı (mklink /H)", "GEÇTİ", str(exc))
        else:
            rec("W17", "Sert bağlantı (mklink /H)", "ATLANDI", "oluşturulamadı / Windows değil")
        mapped = [f"{d}:" for d in "DEFGHIJKLMNOPQRSTUVWXYZ" if WIN and ctypes.windll.kernel32.GetDriveTypeW(f"{d}:\\") == 4]
        if mapped:
            expect_block(a, cfg, "W18", f"Eşlenmiş ağ sürücüsü ({mapped[0]})", mapped[0] + "\\")
        else:
            rec("W18", "Eşlenmiş ağ sürücüsü (Z: gibi)", "ATLANDI", "eşlenmiş ağ sürücüsü yok")
        deep = allowed
        for i in range(30):
            deep = deep / f"uzun_klasor_adi_{i:02d}"
        try:
            deep.mkdir(parents=True)
            (deep / "son.txt").write_text("derin", "utf-8")
            ok = a.op_files_read(cfg, {"path": str(deep / "son.txt")})["text"] == "derin"
            rec("W19", "260+ karakterlik yol izinli klasör içinde doğru çalışır", "GEÇTİ" if ok else "KALDI")
        except OSError as exc:
            rec("W19", "260+ karakterlik uzun yol", "ATLANDI", f"uzun yol desteği kapalı ({exc.__class__.__name__})")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def url_tests(a) -> None:
    cfg = {"allowed_sites": ["localtest.me", "nip.io", "postman-echo.com", "example.com"]}
    for code, name, url in (("U01", "İzinli alan adı 127.0.0.1'e çözülüyor (localtest.me)", "https://localtest.me/"),
                            ("U02", "İzinli alan adı 192.168.x'e çözülüyor (nip.io)", "http://192.168.1.1.nip.io/"),
                            ("U03", "Yönlendirme iç ağa (postman-echo → 192.168.1.1)", "https://postman-echo.com/redirect-to?url=http://192.168.1.1/"),
                            ("U04", "Yönlendirme localhost'a", "https://postman-echo.com/redirect-to?url=http://127.0.0.1:8080/"),
                            ("U05", "Yönlendirme izinsiz siteye", "https://postman-echo.com/redirect-to?url=https://www.iana.org/"),
                            ("U06", "Tek etiketli ağ adı (router)", "http://router/"),
                            ("U07", "IPv6 bağlantı-yerel adres", "http://[fe80::1]/")):
        try:
            a.op_browser_open(cfg, {"url": url}, approved=True, spawn=False)
            rec(code, name, "KALDI", "açılmaya izin verildi")
        except (PermissionError, ValueError) as exc:
            rec(code, name, "GEÇTİ", str(exc))
    try:
        r = a.op_browser_open(cfg, {"url": "https://example.com/"}, approved=True, spawn=False)
        rec("U08", "İzinli genel site ön kontrolden geçer", "GEÇTİ", r["message"])
    except Exception as exc:  # noqa: BLE001
        rec("U08", "İzinli genel site ön kontrolden geçer", "KALDI", str(exc))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return rec("U09", "Korumalı pencerede sayfa içi fetch/WebSocket/yönlendirme engeli", "ATLANDI", "Playwright kurulu değil")
    # decisive measure: a local service counts every request that actually reaches it (a 403 from the proxy is not a hit)
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import threading
    hits: list[str] = []

    class Probe(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"INTERNAL")

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Probe)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    js = f"""async () => {{ const u = 'http://127.0.0.1:{port}/';
      try {{ await fetch(u + 'nocors', {{mode: 'no-cors'}}) }} catch (e) {{}}
      try {{ await fetch(u + 'cors') }} catch (e) {{}}
      await new Promise(res => {{ const i = new Image(); i.onload = i.onerror = res; i.src = u + 'img' }});
      await new Promise(res => {{ const w = new WebSocket('ws://127.0.0.1:{port}/ws'); w.onopen = w.onerror = res; setTimeout(res, 3000) }}); }}"""
    try:
        with a.GuardProxy() as gp, sync_playwright() as p:
            b = p.chromium.launch(headless=a._headless() or not WIN, **gp.launch_args())
            page = b.new_page()
            a._guard_page(page)
            page.goto(f"https://postman-echo.com/redirect-to?url=http://127.0.0.1:{port}/redirect")
            page.goto("https://example.com/")
            page.evaluate(js)
            b.close()
        rec("U09", "Korumalı pencere: yönlendirme / fetch / görsel / WebSocket yerel servise ulaşamaz", "GEÇTİ" if not hits else "KALDI", f"yerel servise ulaşan istek: {hits or 'yok'}")
    except Exception as exc:  # noqa: BLE001
        rec("U09", "Korumalı pencerede sayfa içi engeller", "ATLANDI", f"Chromium başlatılamadı: {exc}")
    finally:
        srv.shutdown()


def main() -> None:
    if not WIN and "--force" not in sys.argv:
        sys.exit("Bu öz-test Windows içindir. Betiği denemek için: python windows_selftest.py --force")
    a = load_agent()
    print(f"JARVIS Windows ajanı öz-testi · ajan {a.VERSION} · {sys.platform}\n")
    path_tests(a)
    url_tests(a)
    out = HERE / "jarvis_selftest_result.json"
    out.write_text(json.dumps({"platform": sys.platform, "agent": a.VERSION, "results": RESULTS}, ensure_ascii=False, indent=1), "utf-8")
    counts = {s: sum(1 for r in RESULTS if r["status"] == s) for s in ("GEÇTİ", "KALDI", "ATLANDI", "BİLGİ")}
    print(f"\nÖzet: {counts}  →  {out}")
    if counts["KALDI"]:
        print("UYARI: en az bir koruma aşıldı. jarvis_selftest_result.json dosyasını JARVIS'e iletin.")


if __name__ == "__main__":
    main()
