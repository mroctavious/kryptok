import base64
import hashlib
import os
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


def sha512_hex(value: str) -> str:
    return hashlib.sha512(value.encode("utf-8")).hexdigest()


def b64e(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def b64d(value: str) -> bytes:
    return base64.b64decode(value.encode("ascii"))


def decode_master_key(value: str) -> bytes:
    key = b64d(value)
    if len(key) != 32:
        raise ValueError("KEY_WRAP_SECRET_B64 must decode to exactly 32 bytes")
    return key


@dataclass(frozen=True)
class CipherResult:
    nonce_b64: str
    tag_b64: str
    ciphertext_b64: str


def aes_gcm_encrypt(key: bytes, plaintext: bytes, aad: bytes = b"") -> CipherResult:
    nonce = os.urandom(12)
    encrypted = AESGCM(key).encrypt(nonce, plaintext, aad)
    ciphertext, tag = encrypted[:-16], encrypted[-16:]
    return CipherResult(b64e(nonce), b64e(tag), b64e(ciphertext))


def aes_gcm_decrypt(key: bytes, nonce_b64: str, tag_b64: str, ciphertext_b64: str, aad: bytes = b"") -> bytes:
    encrypted = b64d(ciphertext_b64) + b64d(tag_b64)
    return AESGCM(key).decrypt(b64d(nonce_b64), encrypted, aad)


def unwrap_key(master_key: bytes, key_doc: dict) -> bytes:
    return aes_gcm_decrypt(
        master_key,
        key_doc["wrap_nonce_b64"],
        key_doc["wrap_tag_b64"],
        key_doc["wrapped_key_b64"],
        key_doc.get("aad", "").encode("utf-8"),
    )

