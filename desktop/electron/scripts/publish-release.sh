#!/usr/bin/env bash
# Publishes a VERIFIED candidate: copies releases/<v>/release.json to release.json, which /api/desktop/version serves
# (installed apps then offer the update). Refuses unless the verification report says every check passed and the
# installer on disk still has exactly the verified SHA-256.
#   bash scripts/publish-release.sh 1.0.1
set -euo pipefail
cd "$(dirname "$0")/.."
V="${1:?kullanım: publish-release.sh <sürüm>}"
REL="releases/${V}"
EXE="dist/JARVIS-Setup-${V}.exe"
[ -f "${REL}/release.json" ] || { echo "HATA: ${REL}/release.json yok (önce build-win.sh)" >&2; exit 1; }
grep -q "^Durum: DOĞRULANDI" "${REL}/SECURITY.md" 2>/dev/null || { echo "HATA: ${REL}/SECURITY.md doğrulama raporu 'Durum: DOĞRULANDI' içermiyor" >&2; exit 1; }
(cd dist && sha256sum -c "../${REL}/JARVIS-Setup-${V}.exe.sha256") || { echo "HATA: ${EXE} doğrulanan dosyayla aynı değil" >&2; exit 1; }
node -e '
const fs=require("fs");const [rel]=process.argv.slice(1);const m=JSON.parse(fs.readFileSync(rel+"/release.json","utf8"));
if(!m.published_at){m.published_at=new Date().toISOString();fs.writeFileSync(rel+"/release.json",JSON.stringify(m,null,2)+"\n");}
fs.writeFileSync("release.json",JSON.stringify(m,null,2)+"\n");console.log("Yayınlandı:",m.version,m.sha256);' "${REL}"
