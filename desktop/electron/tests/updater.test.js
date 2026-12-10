// node --test tests/   (uses the real JARVIS server for the happy path: JARVIS_TEST_SERVER, default = package.json server)
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const http = require("node:http");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const u = require("../updater");
const pkg = require("../package.json");

const SERVER = process.env.JARVIS_TEST_SERVER || pkg.jarvis.defaultServer;
const tmp = () => fs.mkdtempSync(path.join(os.tmpdir(), "jarvis-upd-"));

test("version comparison", () => {
  assert.equal(u.compareVersions("1.0.1", "1.0.0"), 1);
  assert.equal(u.compareVersions("1.10.0", "1.9.9"), 1);
  assert.equal(u.compareVersions("1.0.0", "1.0.0"), 0);
  assert.equal(u.compareVersions("0.9.0", "1.0.0"), -1);
  assert.throws(() => u.compareVersions("1.0", "1.0.0"));
});

test("download host allow-list", () => {
  assert.ok(u.urlAllowed(`${SERVER}/api/desktop/download`, SERVER));
  assert.ok(u.urlAllowed("https://github.com/o/r/releases/download/v1.0.1/JARVIS-Setup-1.0.1.exe", SERVER));
  assert.ok(u.urlAllowed("https://objects.githubusercontent.com/x", SERVER));
  for (const bad of ["http://github.com/x", "https://evil.example/JARVIS-Setup-1.0.1.exe", "https://user:pw@github.com/x", "file:///C:/x.exe", "https://github.com.evil.io/x"]) {
    assert.ok(!u.urlAllowed(bad, SERVER), bad);
  }
});

test("manifest validation rejects malformed data", () => {
  const ok = { version: "1.0.1", sha256: "a".repeat(64), size: 10, file_name: "JARVIS-Setup-1.0.1.exe" };
  assert.ok(u.validateManifest(ok));
  for (const bad of [{ version: "x" }, { sha256: "zz" }, { size: -1 }, { file_name: "..\\evil.exe" }, { file_name: "JARVIS-Setup-1.0.1.exe.bat" }]) {
    assert.throws(() => u.validateManifest({ ...ok, ...bad }), JSON.stringify(bad));
  }
});

test("live server: /api/desktop/version + update detection", async () => {
  const older = await u.checkForUpdate(SERVER, "0.9.0");
  assert.equal(older.available, true, "0.9.0 must see the published version as an update");
  const same = await u.checkForUpdate(SERVER, older.latest.version);
  assert.equal(same.available, false);
  const newer = await u.checkForUpdate(SERVER, "99.0.0");
  assert.equal(newer.available, false);
});

test("live server: real installer download is SHA-256 verified", { timeout: 240000 }, async () => {
  const { latest } = await u.checkForUpdate(SERVER, "0.0.1");
  const dir = tmp();
  const file = await u.downloadVerified(SERVER, latest, dir);
  assert.equal(fs.statSync(file).size, latest.size);
  assert.equal(crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex"), latest.sha256);
  fs.rmSync(dir, { recursive: true, force: true });
});

function stub(routes) {
  const srv = http.createServer((req, res) => {
    const r = routes[req.url];
    if (!r) { res.writeHead(404); return res.end(); }
    res.writeHead(r.status || 200, r.headers || {});
    res.end(r.body || "");
  });
  return new Promise((ok) => srv.listen(0, "127.0.0.1", () => ok({ srv, base: `http://127.0.0.1:${srv.address().port}` })));
}

test("tampered installer is refused and deleted", async () => {
  const real = Buffer.from("REAL-INSTALLER"), fake = Buffer.from("EVIL-INSTALLER");
  const { srv, base } = await stub({ "/api/desktop/download": { body: fake } });
  const m = { version: "1.0.1", file_name: "JARVIS-Setup-1.0.1.exe", size: real.length, sha256: crypto.createHash("sha256").update(real).digest("hex") };
  const dir = tmp();
  await assert.rejects(u.downloadVerified(base, m, dir), /SHA-256/);
  assert.ok(!fs.existsSync(path.join(dir, m.file_name)), "a failed download must not be left on disk");
  srv.close();
});

test("oversized / truncated installer is refused", async () => {
  const body = Buffer.from("0123456789");
  const sha = crypto.createHash("sha256").update(body).digest("hex");
  const { srv, base } = await stub({ "/api/desktop/download": { body } });
  await assert.rejects(u.downloadVerified(base, { version: "1.0.1", file_name: "JARVIS-Setup-1.0.1.exe", size: 5, sha256: sha }, tmp()), /büyük/);
  await assert.rejects(u.downloadVerified(base, { version: "1.0.1", file_name: "JARVIS-Setup-1.0.1.exe", size: 20, sha256: sha }, tmp()), /eksik/);
  srv.close();
});

test("redirect to a non-allowed host is refused (every hop checked)", async () => {
  const { srv, base } = await stub({ "/api/desktop/download": { status: 302, headers: { Location: "https://evil.example/JARVIS-Setup-1.0.1.exe" } } });
  await assert.rejects(u.downloadVerified(base, { version: "1.0.1", file_name: "JARVIS-Setup-1.0.1.exe", size: 1, sha256: "a".repeat(64) }, tmp()), /izin verilmiyor/);
  srv.close();
});

test("manifest pointing to a foreign host is refused", async () => {
  const m = { version: "1.0.1", file_name: "JARVIS-Setup-1.0.1.exe", size: 1, sha256: "a".repeat(64), download_url: "https://evil.example/x.exe" };
  await assert.rejects(u.downloadVerified(SERVER, m, tmp()), /izin verilmiyor/);
});

test("official release lookup per version (About window)", async () => {
  const pub = await u.fetchManifest(SERVER);
  const m = await u.fetchReleaseFor(SERVER, pub.version);
  assert.equal(m.version, pub.version);
  assert.equal(m.sha256, pub.sha256);
  assert.equal(await u.fetchReleaseFor(SERVER, "99.0.0"), null); // unknown / unpublished → null, never a guess
  await assert.rejects(u.fetchReleaseFor(SERVER, "../1.0.0"));
  const lying = async () => ({ status: 200, ok: true, json: async () => ({ ...pub, version: "9.9.9" }) });
  await assert.rejects(u.fetchReleaseFor(SERVER, pub.version, lying), /farklı bir sürüm/);
});

test("local file SHA-256 matches crypto digest", async () => {
  const f = path.join(tmp(), "JARVIS-Setup-1.0.0.exe");
  const data = crypto.randomBytes(3 * 1024 * 1024 + 7);
  fs.writeFileSync(f, data);
  assert.equal(await u.sha256File(f), crypto.createHash("sha256").update(data).digest("hex"));
  await assert.rejects(u.sha256File(f + ".missing"));
});
