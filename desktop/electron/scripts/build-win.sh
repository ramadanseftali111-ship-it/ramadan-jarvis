#!/usr/bin/env bash
# Builds the REAL Windows installer on Linux (x64 or arm64). Never publishes anything:
#   dist/JARVIS-Setup-<v>.exe                     the installer (git-ignored; kept next to older versions)
#   releases/<v>/release.json                     candidate manifest (version, SHA-256, size, notes)
#   releases/<v>/JARVIS-Setup-<v>.exe.sha256      sha256sum-format check file
# Publishing (making installed apps see it) is a separate, gated step: scripts/publish-release.sh <v>
#   cd desktop/electron && yarn install && bash scripts/build-win.sh
# Needs: node, curl, unzip, makensis (apt install nsis), 7z (p7zip-full, verification only).
# Optional code signing: CODESIGN_PFX=<file.pfx> CODESIGN_PFX_PASSWORD=<pw> (+ osslsigncode) signs JARVIS.exe,
#   the uninstaller and the installer. Without them the build is unsigned (Windows shows "Unknown publisher").
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=$(node -p "require('./package.json').version")
EV=$(node -p "require('./package.json').jarvis.electronVersion")
ZIP_NAME="electron-v${EV}-win32-x64.zip"
REL="releases/${VERSION}"
[ -f "${REL}/SECURITY.md" ] && { echo "HATA: ${VERSION} zaten doğrulanmış bir sürüm; yeni derleme için package.json sürümünü artırın." >&2; exit 1; }
mkdir -p .cache build dist "${REL}"

SIGN_ARGS=()
if [ -n "${CODESIGN_PFX:-}" ]; then
  command -v osslsigncode >/dev/null || { echo "HATA: imzalama için osslsigncode gerekli (apt install osslsigncode)" >&2; exit 1; }
  [ -n "${CODESIGN_PFX_PASSWORD:-}" ] || { echo "HATA: CODESIGN_PFX_PASSWORD tanımlı değil" >&2; exit 1; }
  SIGN="$(pwd)/scripts/sign-file.sh"
  SIGN_ARGS=(-DSIGN="${SIGN}")
  echo "==> Kod imzalama AÇIK ($(basename "${CODESIGN_PFX}"))"
else
  echo "==> Kod imzalama KAPALI (sertifika tanımlı değil)"
fi

echo "==> Electron ${EV} (Windows x64) indiriliyor / önbellek"
[ -f ".cache/${ZIP_NAME}" ] || curl -fsSL -o ".cache/${ZIP_NAME}" "https://github.com/electron/electron/releases/download/v${EV}/${ZIP_NAME}"
curl -fsSL "https://github.com/electron/electron/releases/download/v${EV}/SHASUMS256.txt" | grep " \*\?${ZIP_NAME}\$" | sed 's/ \*/  /' | (cd .cache && sha256sum -c -)

echo "==> Uygulama klasörü hazırlanıyor"
APPDIR=build/win-unpacked
rm -rf "${APPDIR}" && mkdir -p "${APPDIR}"
unzip -q ".cache/${ZIP_NAME}" -d "${APPDIR}"
mv "${APPDIR}/electron.exe" "${APPDIR}/JARVIS.exe"
rm -f "${APPDIR}/resources/default_app.asar"
mkdir -p "${APPDIR}/resources/app"
cp package.json main.js updater.js preload.js settings.html about.html "${APPDIR}/resources/app/"
cp assets/icon.ico "${APPDIR}/resources/app/icon.ico"
cp assets/icon.ico "${APPDIR}/JARVIS.ico"

echo "==> İkon + sürüm bilgisi JARVIS.exe içine gömülüyor"
node scripts/pe-resources.mjs set "${APPDIR}/JARVIS.exe" assets/icon.ico "${VERSION}"
[ -n "${CODESIGN_PFX:-}" ] && "${SIGN}" "${APPDIR}/JARVIS.exe"

echo "==> NSIS kurulum dosyası derleniyor"
OUT="dist/JARVIS-Setup-${VERSION}.exe"
rm -f "${OUT}"
makensis -V2 -DVERSION="${VERSION}" -DAPPDIR="$(pwd)/${APPDIR}" -DOUTFILE="$(pwd)/${OUT}" -DICON="$(pwd)/assets/icon.ico" "${SIGN_ARGS[@]}" installer/installer.nsi

echo "==> Aday sürüm bildirimi (${REL}/release.json) — YAYINLANMADI"
node -e '
const fs=require("fs"),c=require("crypto");const [out,ver,rel,signed]=process.argv.slice(1);
const pkg=require("./package.json");const buf=fs.readFileSync(out);const name=require("path").basename(out);
const m={version:ver,file_name:name,sha256:c.createHash("sha256").update(buf).digest("hex"),size:buf.length,
 notes:(pkg.jarvis.releaseNotes||`JARVIS masaüstü ${ver}`),published_at:"",signed:signed==="1",
 electron:pkg.jarvis.electronVersion,built_at:new Date().toISOString(),download_url:"",release_page:""};
fs.writeFileSync(rel+"/release.json",JSON.stringify(m,null,2)+"\n");console.log(JSON.stringify(m));' "${OUT}" "${VERSION}" "${REL}" "$([ -n "${CODESIGN_PFX:-}" ] && echo 1 || echo 0)"
(cd dist && sha256sum "JARVIS-Setup-${VERSION}.exe") > "${REL}/JARVIS-Setup-${VERSION}.exe.sha256"
echo "==> Tamam: ${OUT} ($(du -h "${OUT}" | cut -f1)). Doğrulama sonrası yayınlamak için: bash scripts/publish-release.sh ${VERSION}"
