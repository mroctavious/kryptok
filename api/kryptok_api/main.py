import base64
import time
import uuid
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .config import Settings, get_settings
from .crypto import aes_gcm_decrypt, decode_master_key, sha512_hex, unwrap_key
from .security import Principal, optional_principal, required_principal
from .stego_codec import StegoError, extract_token
from .store import CouchbaseStore, NotFoundError

app = FastAPI(title="Kryptok API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def now_ms() -> int:
    return int(time.time() * 1000)


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def ttl_to_seconds(value: int, unit: str, settings: Settings) -> int:
    multipliers = {"seconds": 1, "minutes": 60, "hours": 3600, "days": 86400}
    if unit not in multipliers:
        raise HTTPException(status_code=422, detail="ttl_unit must be seconds, minutes, hours, or days")
    seconds = value * multipliers[unit]
    if seconds <= 0 or seconds > settings.max_ttl_seconds:
        raise HTTPException(status_code=422, detail=f"ttl must be between 1 and {settings.max_ttl_seconds} seconds")
    return seconds


def parse_subjects(value: str | None) -> list[str]:
    if not value:
        return []
    return sorted({item.strip() for item in value.replace("\n", ",").split(",") if item.strip()})


_store_singleton: CouchbaseStore | None = None

def store(settings: Settings = Depends(get_settings)) -> CouchbaseStore:
    global _store_singleton
    if _store_singleton is None:
        _store_singleton = CouchbaseStore(settings)
    return _store_singleton


def public_transaction(tx: dict) -> dict:
    blocked = {"token", "token_part_a", "token_part_b", "error_trace"}
    return {k: v for k, v in tx.items() if k not in blocked}


def has_access(tx: dict, principal: Principal | None) -> bool:
    if tx.get("mode") == "anonimo":
        return True
    if principal is None:
        return False
    allowed = set(tx.get("allowed_subjects") or [])
    owner = tx.get("owner_subject")
    return owner in principal.identifiers or bool(allowed & principal.identifiers)


def require_access(tx: dict, principal: Principal | None) -> None:
    if not has_access(tx, principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No permission for this token")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True, "service": "kryptok-api"}


@app.post("/v1/tokenizations", status_code=202)
async def create_tokenization(
    file: UploadFile = File(...),
    mode: str = Form("anonimo"),
    ttl_value: int = Form(1),
    ttl_unit: str = Form("hours"),
    allowed_subjects: str | None = Form(None),
    principal: Principal | None = Depends(optional_principal),
    settings: Settings = Depends(get_settings),
    db: CouchbaseStore = Depends(store),
) -> dict:
    if mode not in {"anonimo", "private"}:
        raise HTTPException(status_code=422, detail="mode must be anonimo or private")
    if mode == "private" and principal is None:
        raise HTTPException(status_code=401, detail="private tokens require authentication")

    body = await file.read()
    if not body:
        raise HTTPException(status_code=422, detail="file is empty")
    if len(body) > settings.max_file_bytes:
        raise HTTPException(status_code=413, detail=f"file exceeds {settings.max_file_bytes} bytes")

    ttl_seconds = ttl_to_seconds(ttl_value, ttl_unit, settings)
    op_id = str(uuid.uuid4())
    upload_doc_id = f"upload::{op_id}"
    tx_doc_id = f"tx::{op_id}"
    created = now_ms()
    expires = created + ttl_seconds * 1000
    owner_subject = principal.sub if principal else None

    tx = {
        "type": "transaction",
        "op_id": op_id,
        "state": "Uploading",
        "mode": mode,
        "created_at": iso_now(),
        "created_at_epoch": created,
        "updated_at": iso_now(),
        "expires_at_epoch": expires,
        "ttl_seconds": ttl_seconds,
        "owner_subject": owner_subject,
        "owner_username": principal.username if principal else None,
        "allowed_subjects": parse_subjects(allowed_subjects),
        "upload_doc_id": upload_doc_id,
        "original_filename": file.filename or "kryptok.bin",
        "content_type": file.content_type or "application/octet-stream",
        "size_bytes": len(body),
    }
    upload = {
        "type": "upload",
        "op_id": op_id,
        "state": "uploaded",
        "filename": tx["original_filename"],
        "content_type": tx["content_type"],
        "content_b64": base64.b64encode(body).decode("ascii"),
        "created_at": tx["created_at"],
        "expires_at_epoch": expires,
    }

    db.insert("transactions", tx_doc_id, tx, ttl_seconds)
    db.insert("uploads", upload_doc_id, upload, ttl_seconds)
    tx["state"] = "Ready"
    tx["updated_at"] = iso_now()
    db.replace("transactions", tx_doc_id, tx, ttl_seconds=ttl_seconds)
    db.audit_event(f"audit::{op_id}::created", {"op_id": op_id, "event": "created", "at": iso_now(), "mode": mode})

    return {"op_id": op_id, "state": "Ready", "expires_at_epoch": expires}


@app.get("/v1/tokenizations/{op_id}")
def get_tokenization(
    op_id: str,
    principal: Principal | None = Depends(optional_principal),
    db: CouchbaseStore = Depends(store),
) -> dict:
    tx, _ = db.get("transactions", f"tx::{op_id}")
    if tx.get("mode") == "private":
        require_access(tx, principal)
    return public_transaction(tx)


@app.get("/v1/tokenizations/{op_id}/image")
def get_image(
    op_id: str,
    principal: Principal | None = Depends(optional_principal),
    settings: Settings = Depends(get_settings),
    db: CouchbaseStore = Depends(store),
) -> Response:
    tx, _ = db.get("transactions", f"tx::{op_id}")
    require_access(tx, principal)
    if tx.get("state") != "Done" or not tx.get("image_b64"):
        raise HTTPException(status_code=409, detail="image is not ready")
    data = base64.b64decode(tx["image_b64"].encode("ascii"))
    if len(data) > settings.max_image_bytes:
        raise HTTPException(status_code=500, detail="stored image exceeds configured limit")
    return Response(content=data, media_type=tx.get("image_content_type", "image/png"))


class ShareRequest(BaseModel):
    allowed_subjects: list[str] = Field(default_factory=list)


@app.post("/v1/tokenizations/{op_id}/shares")
def update_shares(
    op_id: str,
    req: ShareRequest,
    principal: Principal = Depends(required_principal),
    db: CouchbaseStore = Depends(store),
) -> dict:
    tx, cas = db.get("transactions", f"tx::{op_id}")
    if tx.get("owner_subject") not in principal.identifiers:
        raise HTTPException(status_code=403, detail="Only the owner can share this token")
    tx["allowed_subjects"] = sorted({item.strip() for item in req.allowed_subjects if item.strip()})
    tx["updated_at"] = iso_now()
    db.replace("transactions", f"tx::{op_id}", tx, cas=cas, ttl_seconds=tx.get("ttl_seconds"))
    return public_transaction(tx)


@app.post("/v1/recover")
async def recover(
    image: UploadFile = File(...),
    principal: Principal | None = Depends(optional_principal),
    settings: Settings = Depends(get_settings),
    db: CouchbaseStore = Depends(store),
) -> Response:
    image_bytes = await image.read()
    if len(image_bytes) > settings.max_image_bytes:
        raise HTTPException(status_code=413, detail=f"image exceeds {settings.max_image_bytes} bytes")
    try:
        token = extract_token(image_bytes)
    except StegoError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    half = len(token) // 2
    token_part_a, token_part_b = token[:half], token[half:]
    cipher_id = f"cipher::{sha512_hex(token_part_a + settings.token_hash_salt)}"
    key_id = f"key::{sha512_hex(token_part_b + settings.token_hash_salt)}"
    try:
        cipher_doc, _ = db.get("ciphertexts", cipher_id)
        key_doc, _ = db.get("keys", key_id)
    except NotFoundError as exc:
        raise HTTPException(status_code=404, detail="token is unknown or expired") from exc

    if cipher_doc.get("expires_at_epoch", 0) < now_ms() or key_doc.get("expires_at_epoch", 0) < now_ms():
        raise HTTPException(status_code=410, detail="token expired")
    tx, _ = db.get("transactions", f"tx::{cipher_doc['op_id']}")
    require_access(tx, principal)

    master_key = decode_master_key(settings.key_wrap_secret_b64)
    data_key = unwrap_key(master_key, key_doc)
    aad = cipher_doc.get("aad", "").encode("utf-8")
    plaintext = aes_gcm_decrypt(data_key, cipher_doc["nonce_b64"], cipher_doc["tag_b64"], cipher_doc["ciphertext_b64"], aad)
    filename = cipher_doc.get("filename") or "kryptok-recovered.bin"
    media_type = cipher_doc.get("content_type") or "application/octet-stream"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"', "X-Kryptok-Op-Id": cipher_doc["op_id"]}
    return Response(content=plaintext, media_type=media_type, headers=headers)

