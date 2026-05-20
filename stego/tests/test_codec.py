from PIL import Image

from kryptok_stego.codec import embed_token, extract_token


def test_embed_extract(tmp_path):
    path = tmp_path / "carrier.png"
    Image.new("RGB", (64, 64), (4, 8, 15)).save(path)
    token = "0123456789abcdef" * 8
    encoded = embed_token(path.read_bytes(), token)
    assert extract_token(encoded) == token

