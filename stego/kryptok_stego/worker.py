import base64
import os
import random
import time
from datetime import datetime, timezone
from io import BytesIO

import requests
from PIL import Image

from .codec import embed_token
from .config import get_settings
from .store import Store


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def local_carrier() -> bytes:
    width, height = 512, 512
    data = bytearray()
    seed_a = random.randint(40, 180)
    seed_b = random.randint(40, 180)
    seed_c = random.randint(40, 180)
    for y in range(height):
        for x in range(width):
            data.extend(
                (
                    (seed_a + x + random.randint(0, 32)) % 256,
                    (seed_b + y + random.randint(0, 32)) % 256,
                    (seed_c + x // 3 + y // 5 + random.randint(0, 32)) % 256,
                )
            )
    img = Image.frombytes("RGB", (width, height), bytes(data))
    out = BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def fetch_carrier(settings) -> bytes:
    if settings.api_ninjas_key:
        try:
            resp = requests.get(
                settings.random_image_url,
                headers={"X-Api-Key": settings.api_ninjas_key, "Accept": "image/*"},
                timeout=15,
            )
            if resp.ok and resp.content:
                return resp.content
        except requests.RequestException:
            pass
    return local_carrier()


def process_one(store: Store, settings) -> bool:
    row = store.find_oldest_tokenized()
    if not row:
        return False
    tx = store.claim(row)
    if tx is None:
        return True
    try:
        upload, upload_cas = store.get_upload(tx["upload_doc_id"])
        token = upload.get("token")
        if not token:
            raise ValueError("token source is missing")
        carrier = fetch_carrier(settings)
        image = embed_token(carrier, token)
        if len(image) > settings.max_image_bytes:
            raise ValueError(f"generated image exceeds {settings.max_image_bytes} bytes")
        tx.pop("token_part_a", None)
        tx.pop("token_part_b", None)
        tx["state"] = "Done"
        tx["image_b64"] = base64.b64encode(image).decode("ascii")
        tx["image_content_type"] = "image/png"
        tx["image_bytes"] = len(image)
        tx["done_at"] = iso_now()
        tx["updated_at"] = tx["done_at"]
        upload = {
            "type": "upload",
            "op_id": tx["op_id"],
            "state": "token-cleared",
            "token_cleared_at": iso_now(),
            "expires_at_epoch": tx["expires_at_epoch"],
        }
        store.replace_upload(tx["upload_doc_id"], upload, upload_cas, tx.get("ttl_seconds", 3600))
        store.replace_transaction(tx["_id"], {k: v for k, v in tx.items() if k != "_id"})
        print({"op_id": tx["op_id"], "event": "imaged", "state": "Done", "image_bytes": len(image)}, flush=True)
    except Exception as exc:  # noqa: BLE001
        store.mark_error(tx, exc.__class__.__name__, str(exc))
        print({"op_id": tx.get("op_id"), "event": "error", "error": str(exc)}, flush=True)
    return True


def main() -> None:
    settings = get_settings()
    store = Store(settings)
    while True:
        did_work = process_one(store, settings)
        if not did_work:
            time.sleep(settings.poll_interval_ms / 1000)


if __name__ == "__main__":
    main()

