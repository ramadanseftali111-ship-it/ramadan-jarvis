"""APK file library stored in SQLite metadata and local files outside SQLite.

No phone/ADB bridge exists yet, so every file reports device_status = not_connected.
"""

import hashlib

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from urllib.parse import quote

from lib.apk import inspect_apk
from lib.apk_store import get_apk_repository
from lib.auth_store import get_auth_repository
from lib.audit import record
from lib.security import require_admin
from models.settings import ApkFile, ApkUpdate

router = APIRouter(prefix="/apks", tags=["apks"])
MAX_BYTES = 150 * 1024 * 1024




def _hash_and_size(fileobj) -> tuple[str, int]:
    h, size = hashlib.sha256(), 0
    fileobj.seek(0)
    while chunk := fileobj.read(1024 * 1024):
        size += len(chunk)
        if size > MAX_BYTES:
            return "", size
        h.update(chunk)
    fileobj.seek(0)
    return h.hexdigest(), size


async def _load(apk_id: str) -> dict:
    doc = get_apk_repository().get(apk_id)
    if not doc:
        raise HTTPException(status_code=404, detail="APK bulunamadı")
    return doc


@router.get("", response_model=list[ApkFile])
async def list_apks() -> list[ApkFile]:
    docs = get_apk_repository().list(200)
    return [ApkFile(**d) for d in docs]


@router.post("", response_model=ApkFile, status_code=201)
async def upload_apk(file: UploadFile = File(...), user: dict = Depends(require_admin)) -> ApkFile:
    name = (file.filename or "uygulama.apk").replace("/", "_").replace("\\", "_")[:150]
    if not name.lower().endswith(".apk"):
        raise HTTPException(status_code=400, detail="Yalnızca .apk dosyaları yüklenebilir")
    digest, size = await run_in_threadpool(_hash_and_size, file.file)
    if size > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Dosya 150 MB sınırını aşıyor")
    if size == 0:
        raise HTTPException(status_code=400, detail="Dosya boş")
    existing = get_apk_repository().get_by_sha256(digest)
    if existing:
        raise HTTPException(status_code=409, detail="Bu APK dosyası zaten yüklenmiş")
    facts = await run_in_threadpool(inspect_apk, file.file)
    if not facts.get("valid_apk"):
        raise HTTPException(status_code=400, detail="Dosya geçerli bir APK değil (AndroidManifest.xml veya .dex bulunamadı)")
    apk = ApkFile(filename=name, size=size, sha256=digest, uploaded_by=user["username"], **facts)
    repository = get_apk_repository()
    def write_apk() -> None:
        with repository.file_path(apk.id).open("wb") as output:
            file.file.seek(0)
            while chunk := file.file.read(1024 * 1024):
                output.write(chunk)
    await run_in_threadpool(write_apk)
    repository.create({**apk.model_dump(mode="json"), "valid_apk": True})
    await record(actor=user["username"], event="apk.uploaded", entity_type="apk", entity_id=apk.id,
                 summary=f"APK yüklendi: {name}", details={"size": size, "package": apk.package_name, "sha256": digest})
    return apk


@router.get("/{apk_id}/download")
async def download_apk(apk_id: str) -> StreamingResponse:
    doc = get_apk_repository().get(apk_id)
    if not doc:
        raise HTTPException(status_code=404, detail="APK bulunamadı")
    path = get_apk_repository().file_path(apk_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="APK dosyası bulunamadı")

    def chunks():
        with path.open("rb") as source:
            while data := source.read(1024 * 1024):
                yield data

    return StreamingResponse(chunks(), media_type="application/vnd.android.package-archive", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(doc['filename'])}", "Content-Length": str(doc["size"])})


@router.patch("/{apk_id}", response_model=ApkFile)
async def update_apk(apk_id: str, body: ApkUpdate, user: dict = Depends(require_admin)) -> ApkFile:
    await _load(apk_id)
    get_apk_repository().update(apk_id, body.model_dump(exclude_unset=True))
    await record(actor=user["username"], event="apk.updated", entity_type="apk", entity_id=apk_id, summary="APK bilgisi güncellendi")
    return ApkFile(**await _load(apk_id))


@router.delete("/{apk_id}", status_code=204)
async def delete_apk(apk_id: str, user: dict = Depends(require_admin)) -> None:
    doc = get_apk_repository().get(apk_id)
    if not doc:
        raise HTTPException(status_code=404, detail="APK bulunamadı")
    get_apk_repository().delete(apk_id)
    await record(actor=user["username"], event="apk.deleted", entity_type="apk", entity_id=apk_id, summary=f"APK silindi: {doc['filename']}")


from lib.capabilities import static  # noqa: E402

static("apk_store", "APK dosya arşivi", "Uygulamalar", "APK yükleme, inceleme ve indirme", module="apks", status="active", detail="", admin_only=True)
static("apk_install", "APK'yı telefona kurma", "Uygulamalar", "Uygulamayı doğrudan telefona yükleme", module="apks", status="unavailable", detail="telefon köprüsü yok")
