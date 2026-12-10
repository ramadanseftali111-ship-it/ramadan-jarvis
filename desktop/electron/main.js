// RAMADAN J.A.R.V.I.S. — Windows desktop shell. The JARVIS interface, AI, memory and data live on the JARVIS server;
// this window shows it without a browser. Local data (server address, sign-in cookies) stays in %APPDATA%\JARVIS and
// is never touched by updates or by the installer.
"use strict";
const { app, BrowserWindow, Menu, dialog, shell, session, ipcMain, Notification, clipboard } = require("electron");
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");
const updater = require("./updater");
const pkg = require("./package.json");

app.setName("JARVIS");
app.setAppUserModelId("com.ramadan.jarvis.desktop");
const CONFIG = () => path.join(app.getPath("userData"), "config.json");
const ICON = path.join(__dirname, "icon.ico");
let win = null;
let settingsWin = null;
let aboutWin = null;
let updating = false;

function readConfig() {
  try { return JSON.parse(fs.readFileSync(CONFIG(), "utf-8")); } catch { return {}; }
}
function serverUrl() {
  return readConfig().server || pkg.jarvis.defaultServer;
}
function normalizeServer(raw) {
  const u = new URL(String(raw || "").trim());
  const local = u.protocol === "http:" && ["localhost", "127.0.0.1"].includes(u.hostname);
  if (u.protocol !== "https:" && !local) throw new Error("Adres https:// ile başlamalı");
  if (u.username || u.password) throw new Error("Adreste kullanıcı adı/şifre olamaz");
  return u.origin;
}
const sameOrigin = (url) => { try { return new URL(url).origin === new URL(serverUrl()).origin; } catch { return false; } };

function createWindow() {
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 960, minHeight: 600, backgroundColor: "#030712", icon: ICON, title: "RAMADAN J.A.R.V.I.S.", show: false,
    webPreferences: { contextIsolation: true, sandbox: true, nodeIntegration: false, spellcheck: false },
  });
  win.once("ready-to-show", () => win.show());
  // the window only ever shows the JARVIS server; every other link opens in the default browser (https only)
  win.webContents.on("will-navigate", (e, url) => { if (!sameOrigin(url)) { e.preventDefault(); openExternal(url); } });
  win.webContents.setWindowOpenHandler(({ url }) => { if (!sameOrigin(url)) openExternal(url); return { action: "deny" }; });
  win.webContents.on("did-fail-load", (_e, code, desc, url, isMain) => { if (isMain && code !== -3) offline(desc, url); });
  win.loadURL(serverUrl());
  if (process.env.JARVIS_SELFTEST) selfTest(); // build verification only (scripts / CI); inert otherwise
}

function selfTest() {
  win.webContents.once("did-finish-load", async () => {
    await new Promise((r) => setTimeout(r, 4000));
    const labels = Menu.getApplicationMenu().items.flatMap((i) => i.submenu.items.map((s) => s.label).filter(Boolean));
    let upd;
    try { upd = await updater.checkForUpdate(serverUrl(), process.env.JARVIS_SELFTEST_VERSION || app.getVersion()); } catch (e) { upd = { error: String(e) }; }
    const title = await win.webContents.executeJavaScript("document.title");
    const login = await win.webContents.executeJavaScript("!!document.querySelector('[data-testid=\"login-username-input\"]')");
    fs.writeFileSync(process.env.JARVIS_SELFTEST, (await win.webContents.capturePage()).toPNG());
    openAbout();
    await new Promise((r) => setTimeout(r, 4000));
    fs.writeFileSync(process.env.JARVIS_SELFTEST.replace(/\.png$/, "") + "-about.png", (await aboutWin.webContents.capturePage()).toPNG());
    const about = await aboutWin.webContents.executeJavaScript("({ version: document.getElementById('version').textContent, sha: document.getElementById('official-sha').textContent, status: document.getElementById('official-status').textContent })");
    console.log("SELFTEST " + JSON.stringify({ url: win.webContents.getURL(), title, login_form: login, menu: labels, update_available: upd.available, latest: upd.latest && upd.latest.version, error: upd.error, about }));
    app.quit();
  });
}

function openExternal(url) {
  try { if (new URL(url).protocol === "https:") shell.openExternal(url); } catch { /* ignore */ }
}

async function offline(desc, url) {
  const r = await dialog.showMessageBox(win, {
    type: "warning", title: "JARVIS sunucusuna ulaşılamadı", buttons: ["Tekrar dene", "Sunucu adresini değiştir", "Kapat"], defaultId: 0, cancelId: 2,
    message: "JARVIS sunucusuna bağlanılamadı.", detail: `${url}\n${desc}\n\nİnternet bağlantınızı ve sunucu adresini kontrol edin.`,
  });
  if (r.response === 0) win.loadURL(serverUrl());
  else if (r.response === 1) openSettings();
  else app.quit();
}

function openSettings() {
  if (settingsWin) return settingsWin.focus();
  settingsWin = localWindow("settings.html", "Sunucu Adresi", 520, 300);
  settingsWin.on("closed", () => { settingsWin = null; });
}

function openAbout() {
  if (aboutWin) return aboutWin.focus();
  aboutWin = localWindow("about.html", "Hakkında", 600, 470);
  aboutWin.on("closed", () => { aboutWin = null; });
}

function localWindow(file, title, width, height) {
  const w = new BrowserWindow({
    width, height, parent: win, modal: true, resizable: false, minimizable: false, maximizable: false, icon: ICON, title,
    backgroundColor: "#030712", autoHideMenuBar: true,
    webPreferences: { contextIsolation: true, sandbox: true, nodeIntegration: false, preload: path.join(__dirname, "preload.js") },
  });
  w.setMenu(null);
  w.loadFile(path.join(__dirname, file));
  return w;
}

// About: the official SHA-256 of THIS version's installer comes from the JARVIS server (an installer cannot contain
// its own hash); "Dosyayı doğrula" hashes any local JARVIS-Setup file and compares it with that official value.
async function officialRelease() {
  try { return { release: await updater.fetchReleaseFor(serverUrl(), app.getVersion()) }; } catch (e) { return { release: null, error: String(e.message || e) }; }
}
ipcMain.handle("about:get", async () => ({ version: app.getVersion(), server: serverUrl(), electron: process.versions.electron, ...(await officialRelease()) }));
ipcMain.handle("about:verify", async () => {
  const pick = await dialog.showOpenDialog(aboutWin || win, { title: "Doğrulanacak kurulum dosyası", properties: ["openFile"], filters: [{ name: "JARVIS kurulum dosyası", extensions: ["exe"] }] });
  if (pick.canceled || !pick.filePaths[0]) return null;
  const file = pick.filePaths[0];
  const name = path.basename(file);
  const m = /^JARVIS-Setup-(\d+\.\d+\.\d+)(?: \(\d+\))?\.exe$/i.exec(name); // browsers may append " (1)"
  let official = null, error = "";
  try { official = m ? await updater.fetchReleaseFor(serverUrl(), m[1]) : (await officialRelease()).release; } catch (e) { error = String(e.message || e); }
  const sha256 = await updater.sha256File(file);
  return { file: name, sha256, size: fs.statSync(file).size, official, match: !!official && official.sha256 === sha256, error };
});
ipcMain.handle("about:copy", (_e, text) => { clipboard.writeText(String(text).slice(0, 200)); return true; });

ipcMain.handle("settings:get", () => ({ server: serverUrl(), defaultServer: pkg.jarvis.defaultServer, version: app.getVersion() }));
ipcMain.handle("settings:save", (_e, raw) => {
  const server = normalizeServer(raw);
  fs.mkdirSync(path.dirname(CONFIG()), { recursive: true });
  fs.writeFileSync(CONFIG(), JSON.stringify({ ...readConfig(), server }, null, 2));
  if (settingsWin) settingsWin.close();
  win.loadURL(server);
  return server;
});

async function checkForUpdates({ silent }) {
  if (updating) return;
  let res;
  try {
    res = await updater.checkForUpdate(serverUrl(), app.getVersion());
  } catch (e) {
    if (!silent) dialog.showMessageBox(win, { type: "error", title: "Güncelleme denetimi", message: "Güncellemeler denetlenemedi.", detail: String(e.message || e) });
    return;
  }
  if (!res.available) {
    if (!silent) dialog.showMessageBox(win, { type: "info", title: "Güncelleme denetimi", message: `En güncel sürümü kullanıyorsunuz (${app.getVersion()}).` });
    return;
  }
  const m = res.latest;
  if (silent && Notification.isSupported()) {
    const n = new Notification({ title: "JARVIS · Yeni sürüm mevcut", body: `${m.version} sürümü hazır. Güncellemek için tıklayın.`, icon: ICON });
    n.on("click", () => promptUpdate(m));
    n.show();
    return;
  }
  promptUpdate(m);
}

async function promptUpdate(m) {
  const r = await dialog.showMessageBox(win, {
    type: "info", title: "Yeni sürüm mevcut", buttons: ["Güncelle", "İndirme sayfasını aç", "Daha sonra"], defaultId: 0, cancelId: 2,
    message: `JARVIS ${m.version} sürümü mevcut (şu an ${app.getVersion()}).`,
    detail: `${m.notes || ""}\n\nHafızanız, ayarlarınız ve kullanıcı verileriniz sunucuda ve %APPDATA%\\JARVIS klasöründe korunur; güncelleme yalnızca program dosyalarını değiştirir.`.trim(),
  });
  if (r.response === 0) return installUpdate(m);
  if (r.response === 1) return manualUpdate(m);
}

async function installUpdate(m) {
  updating = true;
  try {
    const file = await updater.downloadVerified(serverUrl(), m, path.join(os.tmpdir(), "JARVIS-update"), (p) => win && win.setProgressBar(Math.min(p, 1)));
    win.setProgressBar(-1);
    await dialog.showMessageBox(win, { type: "info", title: "Güncelleme hazır", buttons: ["Kur ve yeniden başlat"], message: "İndirme doğrulandı (SHA-256).", detail: "JARVIS kapanacak, güncelleme kurulacak ve uygulama kendiliğinden yeniden açılacak." });
    spawn(file, ["/S", "/UPDATE"], { detached: true, stdio: "ignore", windowsHide: false }).unref();
    app.quit();
  } catch (e) {
    updating = false;
    if (win) win.setProgressBar(-1);
    const r = await dialog.showMessageBox(win, {
      type: "error", title: "Otomatik güncelleme yapılamadı", buttons: ["İndirme sayfasını aç", "Kapat"], defaultId: 0, cancelId: 1,
      message: "Güncelleme otomatik kurulamadı.", detail: `${String(e.message || e)}\n\nGüvenli elle güncelleme: indirme sayfasından JARVIS-Setup-${m.version}.exe dosyasını indirip çalıştırın. Verileriniz korunur.`,
    });
    if (r.response === 0) manualUpdate(m);
  }
}

async function manualUpdate(m) {
  const page = m.release_page || updater.downloadUrlFor(serverUrl(), m);
  await dialog.showMessageBox(win, {
    type: "info", title: "Elle güncelleme", buttons: ["Tamam"],
    message: `JARVIS-Setup-${m.version}.exe dosyasını indirip çalıştırın.`,
    detail: `Dosyanın gerçek olduğunu doğrulamak için PowerShell:\n  Get-FileHash .\\JARVIS-Setup-${m.version}.exe\nBeklenen SHA-256:\n  ${m.sha256}\n\nKurulum mevcut sürümün üzerine yazar; verileriniz korunur.`,
  });
  openExternal(page);
}

function buildMenu() {
  return Menu.buildFromTemplate([
    { label: "JARVIS", submenu: [
      { label: "Yenile", accelerator: "CmdOrCtrl+R", click: () => win && win.reload() },
      { label: "Sunucu Adresi…", click: openSettings },
      { type: "separator" },
      { label: "Güncellemeleri Kontrol Et", click: () => checkForUpdates({ silent: false }) },
      { label: "Hakkında", click: openAbout },
      { type: "separator" },
      { label: "Çıkış", role: "quit" },
    ] },
    { label: "Görünüm", submenu: [
      { label: "Tam ekran", role: "togglefullscreen" }, { label: "Yakınlaştır", role: "zoomIn" }, { label: "Uzaklaştır", role: "zoomOut" }, { label: "Gerçek boyut", role: "resetZoom" },
    ] },
  ]);
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(() => {
    // microphone (wake word "Jarvis") and notifications only for the JARVIS server itself
    session.defaultSession.setPermissionRequestHandler((wc, perm, cb, details) => cb(["media", "notifications", "clipboard-sanitized-write"].includes(perm) && sameOrigin(details.requestingUrl || wc.getURL())));
    session.defaultSession.setPermissionCheckHandler((_wc, perm, origin) => ["media", "notifications", "clipboard-sanitized-write"].includes(perm) && sameOrigin(origin));
    Menu.setApplicationMenu(buildMenu());
    createWindow();
    setTimeout(() => checkForUpdates({ silent: true }), 15000);
  });
  app.on("window-all-closed", () => app.quit());
}
