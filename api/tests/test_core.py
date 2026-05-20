import base64
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image

from kryptok_api.crypto import aes_gcm_decrypt, aes_gcm_encrypt, decode_master_key
from kryptok_api.main import parse_subjects, ttl_to_seconds
from kryptok_api.stego_codec import embed_token, extract_token


class DummySettings:
    max_ttl_seconds = 3600


def test_stego_roundtrip(tmp_path):
    img = Image.new("RGB", (128, 128), (20, 40, 60))
    src = tmp_path / "carrier.png"
    img.save(src)
    token = "a" * 64 + "b" * 64
    encoded = embed_token(src.read_bytes(), token)
    assert extract_token(encoded) == token


def test_aes_gcm_roundtrip():
    key = AESGCM.generate_key(bit_length=256)
    encrypted = aes_gcm_encrypt(key, b"payload", b"op::123")
    assert aes_gcm_decrypt(key, encrypted.nonce_b64, encrypted.tag_b64, encrypted.ciphertext_b64, b"op::123") == b"payload"


def test_master_key_length():
    assert len(decode_master_key(base64.b64encode(os.urandom(32)).decode("ascii"))) == 32


def test_ttl_and_subject_parsing():
    assert ttl_to_seconds(2, "minutes", DummySettings()) == 120
    assert parse_subjects("alice,bob\nalice") == ["alice", "bob"]

