import struct
from io import BytesIO

from PIL import Image

MAGIC = b"KRYPTOK1"


class StegoError(ValueError):
    pass


def _bits(data: bytes):
    for byte in data:
        for shift in range(7, -1, -1):
            yield (byte >> shift) & 1


def embed_token(image_bytes: bytes, token: str) -> bytes:
    payload = MAGIC + struct.pack(">I", len(token.encode("utf-8"))) + token.encode("utf-8")
    with Image.open(BytesIO(image_bytes)) as img:
        rgb = img.convert("RGB")
    pixels = bytearray(rgb.tobytes())
    required_bits = len(payload) * 8
    if required_bits > len(pixels):
        raise StegoError("carrier image does not have enough capacity")
    for idx, bit in enumerate(_bits(payload)):
        pixels[idx] = (pixels[idx] & 0xFE) | bit
    encoded = Image.frombytes("RGB", rgb.size, bytes(pixels))
    out = BytesIO()
    encoded.save(out, format="PNG")
    return out.getvalue()


def extract_token(image_bytes: bytes) -> str:
    with Image.open(BytesIO(image_bytes)) as img:
        rgb = img.convert("RGB")
    raw = rgb.tobytes()
    header_bits = (len(MAGIC) + 4) * 8
    if len(raw) < header_bits:
        raise StegoError("image too small")

    def read_bytes(offset_bits: int, count: int) -> bytes:
        out = bytearray()
        for byte_index in range(count):
            value = 0
            for bit_index in range(8):
                pos = offset_bits + byte_index * 8 + bit_index
                value = (value << 1) | (raw[pos] & 1)
            out.append(value)
        return bytes(out)

    magic = read_bytes(0, len(MAGIC))
    if magic != MAGIC:
        raise StegoError("missing kryptok payload")
    size = struct.unpack(">I", read_bytes(len(MAGIC) * 8, 4))[0]
    if size <= 0 or size > 4096:
        raise StegoError("invalid token size")
    total_bits = (len(MAGIC) + 4 + size) * 8
    if total_bits > len(raw):
        raise StegoError("truncated payload")
    token = read_bytes((len(MAGIC) + 4) * 8, size).decode("utf-8")
    if len(token) < 32:
        raise StegoError("token is too short")
    return token

