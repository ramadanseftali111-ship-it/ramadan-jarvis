// JARVIS desktop updater — pure Node (no Electron APIs) so it can be tested headless.
// Trust model: the manifest comes from YOUR JARVIS server (/api/desktop/version); the installer is accepted only if
//  (1) it is downloaded over HTTPS from the server itself or GitHub's release hosts (every redirect hop re-checked),
//  (2) its size and SHA-256 match the manifest exactly. Anything else is deleted and the manual path is offered.
"use strict";
const crypto = require("crypto");
const fs = require("fs");
const path = require("path");

const RELEASE_HOSTS = ["github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com", "github-releases.githubusercontent.com"];
const SEMVER = /^(\d+)\.(\d+)\.(\d+)$/;
const MAX_SIZE = 600 * 1024 * 1024;

function compareVersions(a, b) {
  const pa = SEMVER.exec(a), pb = SEMVER.exec(b);
  if (!pa || !pb) throw new Error(`Geçersiz sürüm: ${!pa ? a : b}`);
  for (let i = 1; i <= 3; i++) {
    const d = Number(pa[i]) - Number(pb[i]);
    if (d) return Math.sign(d);
  }
  return 0;
}

function validateManifest(m) {
  if (!m || typeof m !== "object") throw new Error("Sürüm bilgisi okunamadı");
  if (!SEMVER.test(String(m.version))) throw new Error("Sürüm numarası geçersiz");
  if (!/^[a-f0-9]{64}$/.test(String(m.sha256))) throw new Error("SHA-256 özeti geçersiz");
  if (!Number.isInteger(m.size) || m.size <= 0 || m.size > MAX_SIZE) throw new Error("Dosya boyutu geçersiz");
  if (!/^JARVIS-Setup-\d+\.\d+\.\d+\.exe$/.test(String(m.file_name))) throw new Error("Dosya adı geçersiz");
  return m;
}

function isLocal(u) {
  return u.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(u.hostname);
}

function urlAllowed(url, server) {
  let u, s;
  try { u = new URL(url); s = new URL(server); } catch { return false; }
  if (u.username || u.password) return false;
  if (u.protocol !== "https:" && !isLocal(u)) return false;
  return u.host === s.host || RELEASE_HOSTS.includes(u.hostname);
}

async function fetchManifest(server, fetchImpl = fetch) {
  const r = await fetchImpl(new URL("/api/desktop/version", server).href, { cache: "no-store", headers: { Accept: "application/json" } });
  if (r.status === 404) return null; // nothing published yet
  if (!r.ok) throw new Error(`Sunucu sürüm bilgisini vermedi (HTTP ${r.status})`);
  return validateManifest(await r.json());
}

async function checkForUpdate(server, currentVersion, fetchImpl = fetch) {
  const m = await fetchManifest(server, fetchImpl);
  if (!m) return { available: false, latest: null };
  return { available: compareVersions(m.version, currentVersion) > 0, latest: m };
}

/** Official manifest of one published version (About window: "is my installer the real one?"). null = not published. */
async function fetchReleaseFor(server, version, fetchImpl = fetch) {
  if (!SEMVER.test(String(version))) throw new Error(`Geçersiz sürüm: ${version}`);
  const r = await fetchImpl(new URL(`/api/desktop/releases/${version}`, server).href, { cache: "no-store", headers: { Accept: "application/json" } });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`Sunucu sürüm bilgisini vermedi (HTTP ${r.status})`);
  const m = validateManifest(await r.json());
  if (m.version !== version) throw new Error("Sunucu farklı bir sürümün bilgisini döndürdü");
  return m;
}

/** Streams a local file through SHA-256 (no size limit in memory). */
function sha256File(file) {
  return new Promise((resolve, reject) => {
    const h = crypto.createHash("sha256");
    fs.createReadStream(file).on("error", reject).on("data", (c) => h.update(c)).on("end", () => resolve(h.digest("hex")));
  });
}

function downloadUrlFor(server, m) {
  return m.download_url || new URL("/api/desktop/download", server).href;
}

/** Manual redirects so every hop is checked against the allow-list. Streams to disk while hashing. */
async function downloadVerified(server, m, destDir, onProgress = () => {}, fetchImpl = fetch) {
  let url = downloadUrlFor(server, m);
  let res;
  for (let hop = 0; hop < 6; hop++) {
    if (!urlAllowed(url, server)) throw new Error(`İndirme adresine izin verilmiyor: ${new URL(url).host}`);
    res = await fetchImpl(url, { redirect: "manual" });
    if (res.status >= 300 && res.status < 400 && res.headers.get("location")) { url = new URL(res.headers.get("location"), url).href; continue; }
    break;
  }
  if (!res || !res.ok || !res.body) throw new Error(`İndirme başarısız (HTTP ${res ? res.status : "?"})`);
  fs.mkdirSync(destDir, { recursive: true });
  const file = path.join(destDir, m.file_name);
  const hash = crypto.createHash("sha256");
  const out = fs.createWriteStream(file);
  let got = 0;
  try {
    for await (const chunk of res.body) {
      got += chunk.length;
      if (got > m.size) throw new Error("Dosya beklenenden büyük");
      hash.update(chunk);
      if (!out.write(chunk)) await new Promise((r) => out.once("drain", r));
      onProgress(got / m.size);
    }
    await new Promise((r, j) => out.end((e) => (e ? j(e) : r())));
    const digest = hash.digest("hex");
    if (got !== m.size) throw new Error(`Dosya eksik indi (${got}/${m.size} bayt)`);
    if (digest !== m.sha256) throw new Error("SHA-256 doğrulaması başarısız: dosya yayınlanan sürümle aynı değil");
    return file;
  } catch (e) {
    out.destroy();
    fs.rmSync(file, { force: true });
    throw e;
  }
}

module.exports = { compareVersions, validateManifest, urlAllowed, fetchManifest, fetchReleaseFor, sha256File, checkForUpdate, downloadUrlFor, downloadVerified, RELEASE_HOSTS };
