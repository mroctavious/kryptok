#!/usr/bin/env python3
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API_BASE = os.getenv("KRYPTOK_API_BASE", "http://localhost:8080").rstrip("/")
KEYCLOAK_BASE = os.getenv("KRYPTOK_KEYCLOAK_BASE", "http://localhost:8081").rstrip("/")
REALM = os.getenv("KEYCLOAK_REALM", "kryptok")
CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID", "kryptok-gui")
TIMEOUT_SECONDS = int(os.getenv("KRYPTOK_SMOKE_TIMEOUT", "180"))


@dataclass
class HttpResult:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> dict:
        return json.loads(self.body.decode("utf-8"))


def request(method: str, url: str, body: bytes | None = None, headers: dict[str, str] | None = None) -> HttpResult:
    request_headers = {"User-Agent": "KryptokSmoke/1.0", "Accept": "*/*"}
    request_headers.update(headers or {})
    req = Request(url, data=body, headers=request_headers, method=method)
    try:
        with urlopen(req, timeout=20) as resp:
            return HttpResult(resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read())
    except HTTPError as exc:
        return HttpResult(exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read())
    except URLError as exc:
        raise RuntimeError(f"{method} {url} failed: {exc}") from exc


def wait_http(name: str, url: str) -> None:
    deadline = time.time() + TIMEOUT_SECONDS
    last = ""
    while time.time() < deadline:
        try:
            res = request("GET", url)
            if 200 <= res.status < 500:
                print(f"[ok] {name} reachable")
                return
            last = f"status={res.status}"
        except Exception as exc:  # noqa: BLE001
            last = str(exc)
        time.sleep(2)
    raise RuntimeError(f"{name} did not become reachable: {last}")


def form_urlencoded(url: str, values: dict[str, str]) -> HttpResult:
    body = urlencode(values).encode("utf-8")
    return request("POST", url, body, {"Content-Type": "application/x-www-form-urlencoded"})


def token(username: str, password: str) -> str:
    res = form_urlencoded(
        f"{KEYCLOAK_BASE}/realms/{REALM}/protocol/openid-connect/token",
        {
            "grant_type": "password",
            "client_id": CLIENT_ID,
            "username": username,
            "password": password,
        },
    )
    if res.status != 200:
        raise RuntimeError(f"Keycloak token for {username} failed: {res.status} {res.body[:200]!r}")
    return res.json()["access_token"]


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----kryptok-{uuid.uuid4().hex}"
    parts: list[bytes] = []
    for name, value in fields.items():
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        parts.append(value.encode())
        parts.append(b"\r\n")
    for name, (filename, data, content_type) in files.items():
        parts.append(f"--{boundary}\r\n".encode())
        parts.append(f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode())
        parts.append(f"Content-Type: {content_type}\r\n\r\n".encode())
        parts.append(data)
        parts.append(b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def upload_file(data: bytes, filename: str, mode: str, bearer: str | None = None, allowed: str = "") -> str:
    body, content_type = multipart(
        {"mode": mode, "ttl_value": "5", "ttl_unit": "minutes", "allowed_subjects": allowed},
        {"file": (filename, data, "application/octet-stream")},
    )
    headers = {"Content-Type": content_type}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    res = request("POST", f"{API_BASE}/v1/tokenizations", body, headers)
    if res.status != 202:
        raise RuntimeError(f"upload {mode} failed: {res.status} {res.body[:300]!r}")
    op_id = res.json()["op_id"]
    print(f"[ok] upload {mode}: {op_id}")
    return op_id


def get_status(op_id: str, bearer: str | None = None) -> dict:
    headers = {}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    res = request("GET", f"{API_BASE}/v1/tokenizations/{op_id}", headers=headers)
    if res.status != 200:
        raise RuntimeError(f"status {op_id} failed: {res.status} {res.body[:300]!r}")
    return res.json()


def wait_done(op_id: str, bearer: str | None = None) -> dict:
    deadline = time.time() + TIMEOUT_SECONDS
    last_state = "unknown"
    while time.time() < deadline:
        tx = get_status(op_id, bearer)
        last_state = tx.get("state", "unknown")
        if last_state == "Done":
            print(f"[ok] {op_id} reached Done")
            return tx
        if last_state == "Error":
            raise RuntimeError(f"{op_id} entered Error: {tx.get('error_code')} {tx.get('error_message')}")
        time.sleep(2)
    raise RuntimeError(f"{op_id} timed out waiting for Done, last_state={last_state}")


def image(op_id: str, bearer: str | None = None) -> bytes:
    headers = {}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    res = request("GET", f"{API_BASE}/v1/tokenizations/{op_id}/image", headers=headers)
    if res.status != 200:
        raise RuntimeError(f"image {op_id} failed: {res.status} {res.body[:300]!r}")
    print(f"[ok] image {op_id}: {len(res.body)} bytes")
    return res.body


def recover(img: bytes, bearer: str | None = None) -> HttpResult:
    body, content_type = multipart({}, {"image": ("carrier.png", img, "image/png")})
    headers = {"Content-Type": content_type}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    return request("POST", f"{API_BASE}/v1/recover", body, headers)


def share(op_id: str, allowed_subjects: list[str], bearer: str) -> None:
    res = request(
        "POST",
        f"{API_BASE}/v1/tokenizations/{op_id}/shares",
        json.dumps({"allowed_subjects": allowed_subjects}).encode("utf-8"),
        {"Authorization": f"Bearer {bearer}", "Content-Type": "application/json"},
    )
    if res.status != 200:
        raise RuntimeError(f"share failed: {res.status} {res.body[:300]!r}")
    print(f"[ok] shared {op_id} with {allowed_subjects}")


def assert_recovered(label: str, img: bytes, expected: bytes, bearer: str | None = None) -> None:
    res = recover(img, bearer)
    if res.status != 200:
        raise RuntimeError(f"{label} recover failed: {res.status} {res.body[:300]!r}")
    if res.body != expected:
        raise RuntimeError(f"{label} recovered bytes differ")
    print(f"[ok] {label} recovered byte-exact")


def assert_forbidden(label: str, img: bytes, bearer: str | None = None) -> None:
    res = recover(img, bearer)
    if res.status != 403:
        raise RuntimeError(f"{label} expected 403, got {res.status}: {res.body[:300]!r}")
    print(f"[ok] {label} forbidden as expected")


def main() -> int:
    wait_http("api", f"{API_BASE}/healthz")
    wait_http("keycloak", f"{KEYCLOAK_BASE}/realms/{REALM}")

    alice = token("alice", "Kryptok123!")
    bob = token("bob", "Kryptok123!")
    print("[ok] keycloak tokens acquired")

    anon_bytes = f"kryptok-anon-{uuid.uuid4()}".encode("utf-8")
    anon_op = upload_file(anon_bytes, "anon.txt", "anonimo")
    wait_done(anon_op)
    anon_img = image(anon_op)
    assert_recovered("anonimo", anon_img, anon_bytes)

    private_bytes = f"kryptok-private-{uuid.uuid4()}".encode("utf-8")
    private_op = upload_file(private_bytes, "private.txt", "private", alice)
    wait_done(private_op, alice)
    private_img = image(private_op, alice)
    assert_forbidden("private anonymous", private_img)
    assert_forbidden("private bob before share", private_img, bob)
    share(private_op, ["bob", "bob@kryptok.local"], alice)
    assert_recovered("private bob after share", private_img, private_bytes, bob)

    print("[ok] integration smoke passed")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"[fail] {exc}", file=sys.stderr)
        raise SystemExit(1)

