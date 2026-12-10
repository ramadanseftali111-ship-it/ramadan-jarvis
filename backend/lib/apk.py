"""Reads basic facts from an APK with no extra dependencies: zip sanity + the binary AndroidManifest.xml.

Only the root `manifest` (package, versionCode, versionName) and `uses-sdk` (minSdkVersion) attributes are read.
Any parsing problem simply yields fewer fields — an upload never fails because of the parser.
"""

import struct
import zipfile
from typing import IO

ATTR_BY_RES_ID = {0x0101021B: "versionCode", 0x0101021C: "versionName", 0x0101020C: "minSdkVersion"}
WANTED = {"package", "versionCode", "versionName", "minSdkVersion"}


def _string_pool(buf: bytes, off: int) -> list[str]:
    _t, hsize, _size, count, _styles, flags, strings_start, _ = struct.unpack_from("<HHIIIIII", buf, off)
    utf8 = bool(flags & 0x100)
    offsets = struct.unpack_from(f"<{count}I", buf, off + hsize)
    base = off + strings_start
    out: list[str] = []
    for o in offsets:
        p = base + o
        if utf8:
            p += 2 if buf[p] & 0x80 else 1  # skip UTF-16 length
            n = buf[p]
            if n & 0x80:
                n = ((n & 0x7F) << 8) | buf[p + 1]
                p += 2
            else:
                p += 1
            out.append(buf[p:p + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", buf, p)[0]
            p += 2
            if n & 0x8000:
                n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", buf, p)[0]
                p += 2
            out.append(buf[p:p + n * 2].decode("utf-16-le", "replace"))
    return out


def parse_manifest(buf: bytes) -> dict[str, str]:
    info: dict[str, str] = {}
    if len(buf) < 8 or struct.unpack_from("<H", buf, 0)[0] != 0x0003:
        return info
    off = struct.unpack_from("<H", buf, 2)[0]
    strings: list[str] = []
    res_ids: list[int] = []
    while off + 8 <= len(buf):
        ctype, hsize, csize = struct.unpack_from("<HHI", buf, off)
        if csize < 8:
            break
        if ctype == 0x0001:
            strings = _string_pool(buf, off)
        elif ctype == 0x0180:
            res_ids = list(struct.unpack_from(f"<{(csize - hsize) // 4}I", buf, off + hsize))
        elif ctype == 0x0102:
            name_idx = struct.unpack_from("<I", buf, off + 20)[0]
            tag = strings[name_idx] if name_idx < len(strings) else ""
            if tag in ("manifest", "uses-sdk"):
                a_start, a_size, a_count = struct.unpack_from("<HHH", buf, off + 24)
                for i in range(a_count):
                    _ns, nidx, raw, _sz, _res0, dtype, data = struct.unpack_from("<IIIHBBI", buf, off + 16 + a_start + i * a_size)
                    name = ATTR_BY_RES_ID.get(res_ids[nidx], "") if nidx < len(res_ids) else ""
                    name = name or (strings[nidx] if nidx < len(strings) else "")
                    if name not in WANTED:
                        continue
                    if raw != 0xFFFFFFFF and raw < len(strings):
                        info[name] = strings[raw]
                    elif dtype == 0x03 and data < len(strings):
                        info[name] = strings[data]
                    elif dtype in (0x10, 0x11):
                        info[name] = str(data)
            if tag == "uses-sdk":
                break
        off += csize
    return info


def inspect_apk(fileobj: IO[bytes]) -> dict:
    """Returns valid_apk + manifest facts. The stream is rewound afterwards."""
    result: dict = {"valid_apk": False}
    try:
        fileobj.seek(0)
        with zipfile.ZipFile(fileobj) as zf:
            names = set(zf.namelist())
            result["valid_apk"] = "AndroidManifest.xml" in names and any(n.endswith(".dex") for n in names)
            if "AndroidManifest.xml" in names:
                info = parse_manifest(zf.read("AndroidManifest.xml"))
                result.update(package_name=info.get("package"), version_name=info.get("versionName"),
                              version_code=info.get("versionCode"), min_sdk=info.get("minSdkVersion"))
    except Exception:
        pass
    finally:
        fileobj.seek(0)
    return result
