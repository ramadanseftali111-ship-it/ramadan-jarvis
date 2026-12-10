#!/usr/bin/env bash
# Authenticode-signs one PE file in place (SHA-256 + RFC 3161 timestamp). Called by build-win.sh and by makensis
# (!finalize / !uninstfinalize). Needs CODESIGN_PFX, CODESIGN_PFX_PASSWORD; optional CODESIGN_TIMESTAMP_URL.
set -euo pipefail
f="$1"
ts="${CODESIGN_TIMESTAMP_URL:-http://timestamp.digicert.com}"
tmp="${f}.signed"
rm -f "${tmp}"
osslsigncode sign -pkcs12 "${CODESIGN_PFX}" -readpass <(printf '%s' "${CODESIGN_PFX_PASSWORD}") \
  -h sha256 -n "RAMADAN J.A.R.V.I.S." -ts "${ts}" -in "${f}" -out "${tmp}" >/dev/null
mv -f "${tmp}" "${f}"
echo "    imzalandı: $(basename "${f}")"
