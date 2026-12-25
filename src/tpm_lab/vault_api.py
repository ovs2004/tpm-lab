"""HTTP-доступ к measured vault.

Сервис нужен там, где секрет приложения нельзя держать в файле рядом с
конфигурацией. Клиент передаёт конфигурацию и документ. В ответ приходит
бандл: шифртекст, запечатанный объект ключа и подпись квитанции.
Повторное открытие с той же конфигурацией возвращает документ. Другая
конфигурация получает отказ policy от TPM.

На образе с шифром внутри TPM в запросе можно выбрать kuznyechik или
magma и режим ctr, ofb, cbc, cfb, ecb. Открытие берёт режим из бандла.
Сырые 32 байта ключа в ответ не входят. Документ возвращается байтами:
текст показывается как UTF-8 или Windows-1251, картинка остаётся картинкой.

Запуск внутри образа, где уже поднят swtpm:

    python3 -m tpm_lab.vault_api
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from tpm_lab.present import present_document
from tpm_lab.vault import IntegrityError, MeasuredVault, PolicyRejected, VaultError, connect

MAX_BODY = 2_000_000
MAX_DOCUMENT = 65_536
PAGE = Path(__file__).with_name("vault_page.html")
SAMPLES = Path(__file__).resolve().parents[2] / "demos" / "samples"
CIPHERS = ("kuznyechik", "magma")
MODES = ("ctr", "ofb", "cbc", "cfb", "ecb")
SAMPLE_TYPES = {
    "personnel-config.txt": "text/plain; charset=utf-8",
    "personnel-config-v2.txt": "text/plain; charset=utf-8",
    "ledger-config.txt": "text/plain; charset=utf-8",
    "ledger-config-v2.txt": "text/plain; charset=utf-8",
    "zayavka.txt": "text/plain; charset=utf-8",
    "zapiska-cp1251.txt": "text/plain; charset=windows-1251",
    "db-secret.txt": "text/plain; charset=utf-8",
    "scan.png": "image/png",
}


def _document_from_request(payload: dict) -> bytes:
    if "document" in payload and "document_b64" in payload:
        raise VaultError("pass either document or document_b64")
    if "document" in payload:
        if not isinstance(payload["document"], str):
            raise VaultError("document must be a string")
        raw = payload["document"].encode()
    elif "document_b64" in payload:
        import base64

        try:
            raw = base64.b64decode(payload["document_b64"], validate=True)
        except Exception as exc:
            raise VaultError("document_b64 is not base64") from exc
    else:
        raise VaultError("document is missing")
    if len(raw) > MAX_DOCUMENT:
        raise VaultError("document is too large")
    return raw


def _config_from_request(payload: dict) -> bytes:
    config = payload.get("config")
    if not isinstance(config, str) or not config:
        raise VaultError("config must be a non-empty string")
    return config.encode()


def _cipher_from_request(payload: dict, vault) -> str:
    cipher = payload.get("cipher", "kuznyechik")
    if not isinstance(cipher, str) or cipher not in CIPHERS:
        raise VaultError("cipher must be kuznyechik or magma")
    if cipher == "magma" and not getattr(vault, "supports_magma", False):
        raise VaultError("cipher is not available")
    return cipher


def _mode_from_request(payload: dict) -> str:
    mode = payload.get("mode", "ctr")
    if not isinstance(mode, str):
        raise VaultError("mode must be ctr, ofb, cbc, cfb or ecb")
    mode = mode.strip().lower()
    if mode not in MODES:
        raise VaultError("mode must be ctr, ofb, cbc, cfb or ecb")
    return mode


def _safe_name(name: str) -> str:
    cleaned = name.replace("\\", "/").split("/")[-1].strip()
    if not cleaned or cleaned in {".", ".."}:
        return "document.bin"
    return cleaned[:180]


def _boundary(content_type: str) -> bytes:
    marker = "boundary="
    if marker not in content_type:
        raise VaultError("multipart boundary is missing")
    value = content_type.split(marker, 1)[1].strip()
    if value.startswith('"'):
        value = value[1 : value.find('"', 1)]
    else:
        value = value.split(";", 1)[0].strip()
    if not value:
        raise VaultError("multipart boundary is missing")
    try:
        return value.encode("ascii")
    except UnicodeEncodeError as exc:
        raise VaultError("multipart boundary is missing") from exc


def _multipart(content_type: str, body: bytes) -> dict[str, dict]:
    boundary = _boundary(content_type)
    fields: dict[str, dict] = {}
    for part in body.split(b"--" + boundary):
        if part in (b"", b"--", b"--\r\n") or part.startswith(b"--"):
            continue
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        head, sep, data = part.partition(b"\r\n\r\n")
        if not sep:
            continue
        name = ""
        filename = ""
        for line in head.decode("utf-8", "replace").split("\r\n"):
            if "content-disposition" not in line.lower():
                continue
            for piece in line.split(";"):
                piece = piece.strip()
                if piece.startswith("name="):
                    name = piece.split("=", 1)[1].strip().strip('"')
                elif piece.startswith("filename="):
                    filename = piece.split("=", 1)[1].strip().strip('"')
        if name:
            fields[name] = {"filename": filename, "data": data}
    return fields


def _require_bytes(fields: dict, name: str) -> bytes:
    field = fields.get(name)
    if field is None or not field["data"]:
        raise VaultError(f"{name} is missing")
    return field["data"]


def make_handler(vault):
    class Handler(BaseHTTPRequestHandler):
        server_version = "tpm-lab-vault/1"
        files: dict[str, bytes] = {}

        def log_message(self, fmt: str, *args) -> None:
            print(f"[api] {self.address_string()} {fmt % args}")

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self._send_page()
                return
            if path.startswith("/v1/ciphertext/"):
                token = path.removeprefix("/v1/ciphertext/")
                blob = self.files.get(token)
                if blob is None or "/" in token:
                    self._send(404, {"error": "not-found"})
                    return
                self._send_file(blob, "ciphertext.bin")
                return
            if path.startswith("/samples/"):
                name = path.removeprefix("/samples/")
                mime = SAMPLE_TYPES.get(name)
                sample = SAMPLES / name if mime else None
                if sample is None or not sample.is_file():
                    self._send(404, {"error": "not-found"})
                    return
                body = sample.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path != "/v1/health":
                self._send(404, {"error": "not-found"})
                return
            try:
                from tpm_lab.ops import random_bytes

                sample = random_bytes(vault.ectx, 16)
            except Exception as exc:
                self._send(503, {"error": "tpm-unavailable", "detail": str(exc)})
                return
            if len(sample) != 16:
                self._send(503, {"error": "tpm-unavailable"})
                return
            inside = bool(getattr(vault, "supports_magma", False))
            ciphers = ["kuznyechik", "magma"] if inside else ["kuznyechik"]
            modes = list(MODES) if inside else ["ctr"]
            self._send(
                200,
                {
                    "tpm": "ok",
                    "random_bytes": 16,
                    "mode": "ctr",
                    "ciphers": ciphers,
                    "modes": modes,
                },
            )

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if hasattr(vault, "journal"):
                vault.journal = []
            try:
                if path == "/v1/protect":
                    config, document, cipher, mode, filename = self._protect_input()
                    bundle = self._protect(config, document, cipher, mode)
                    bundle["filename"] = filename
                    payload = {"bundle": bundle, "filename": filename}
                    if hasattr(vault, "verdict"):
                        payload["verdict"] = vault.verdict(config, document, bundle)
                    journal = list(getattr(vault, "journal", []) or [])
                    if journal:
                        payload["journal"] = journal
                    raw = __import__("base64").b64decode(bundle["ciphertext"])
                    payload["ciphertext_url"] = self._store_ciphertext(raw)
                    payload["ciphertext_size"] = len(raw)
                    self._send(200, payload)
                    return
                if path == "/v1/open":
                    config, bundle = self._open_input()
                    document = vault.open(config, bundle)
                    filename = bundle.get("filename") if isinstance(bundle.get("filename"), str) else ""
                    payload = present_document(document, _safe_name(filename) if filename else "document.bin")
                    journal = list(getattr(vault, "journal", []) or [])
                    if journal:
                        payload["journal"] = journal
                    self._send(200, payload)
                    return
                self._send(404, {"error": "not-found"})
            except PolicyRejected as exc:
                self._send(exc.status, self._with_journal({"error": exc.code, "rc": str(exc)}))
            except IntegrityError as exc:
                self._send(exc.status, self._with_journal({"error": exc.code}))
            except VaultError as exc:
                self._send(exc.status, self._with_journal({"error": exc.code, "detail": str(exc)}))
            except UnicodeDecodeError:
                self._send(422, self._with_journal({"error": "document-is-not-utf8"}))
            except Exception as exc:
                self._send(500, self._with_journal({"error": "tpm-error", "detail": str(exc)}))

        def _protect(self, config: bytes, document: bytes, cipher: str, mode: str):
            if getattr(vault, "supports_magma", False):
                return vault.protect(config, document, cipher, mode)
            if mode != "ctr":
                raise VaultError("mode is not available")
            return vault.protect(config, document)

        def _protect_input(self) -> tuple[bytes, bytes, str, str, str]:
            content_type = self.headers.get("Content-Type", "")
            if content_type.startswith("multipart/form-data"):
                fields = _multipart(content_type, self._read_body())
                config = _require_bytes(fields, "config")
                document = _require_bytes(fields, "document")
                if len(document) > MAX_DOCUMENT:
                    raise VaultError("document is too large")
                cipher = "kuznyechik"
                if "cipher" in fields and fields["cipher"]["data"]:
                    cipher = fields["cipher"]["data"].decode().strip()
                mode = "ctr"
                if "mode" in fields and fields["mode"]["data"]:
                    mode = fields["mode"]["data"].decode().strip()
                filename = "document.bin"
                if "document" in fields and fields["document"]["filename"]:
                    filename = _safe_name(fields["document"]["filename"])
                return (
                    config,
                    document,
                    _cipher_from_request({"cipher": cipher}, vault),
                    _mode_from_request({"mode": mode}),
                    filename,
                )
            payload = self._read_json()
            filename = payload.get("filename", "document.txt")
            if not isinstance(filename, str):
                raise VaultError("filename must be a string")
            return (
                _config_from_request(payload),
                _document_from_request(payload),
                _cipher_from_request(payload, vault),
                _mode_from_request(payload),
                _safe_name(filename),
            )

        def _open_input(self) -> tuple[bytes, dict]:
            content_type = self.headers.get("Content-Type", "")
            if content_type.startswith("multipart/form-data"):
                fields = _multipart(content_type, self._read_body())
                config = _require_bytes(fields, "config")
                raw = _require_bytes(fields, "bundle")
                try:
                    bundle = json.loads(raw.decode())
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise VaultError("bundle is not json") from exc
                if not isinstance(bundle, dict):
                    raise VaultError("bundle must be an object")
                return config, bundle
            payload = self._read_json()
            config = _config_from_request(payload)
            bundle = payload.get("bundle")
            if not isinstance(bundle, dict):
                raise VaultError("bundle must be an object")
            return config, bundle

        def _with_journal(self, payload: dict) -> dict:
            journal = list(getattr(vault, "journal", []) or [])
            if journal:
                payload = {**payload, "journal": journal}
            return payload

        def _store_ciphertext(self, raw: bytes) -> str:
            token = secrets.token_urlsafe(16)
            self.files[token] = raw
            while len(self.files) > 32:
                self.files.pop(next(iter(self.files)))
            return f"/v1/ciphertext/{token}"

        def _read_body(self) -> bytes:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                raise VaultError("unexpected body length")
            return self.rfile.read(length)

        def _read_json(self) -> dict:
            raw = self._read_body()
            try:
                payload = json.loads(raw.decode())
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise VaultError("body is not json") from exc
            if not isinstance(payload, dict):
                raise VaultError("body must be a json object")
            return payload

        def _send_page(self) -> None:
            if not PAGE.is_file():
                self._send(500, {"error": "page-missing"})
                return
            body = PAGE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, body: bytes, name: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def serve_background() -> tuple[HTTPServer, int]:
    """Сервер в отдельном потоке. ESAPI открывается там же, где идут запросы."""

    started = threading.Event()
    box: dict = {}

    def run() -> None:
        ectx = connect()
        vault = MeasuredVault(ectx)
        server = HTTPServer(("127.0.0.1", 0), make_handler(vault))
        box["server"] = server
        box["ectx"] = ectx
        started.set()
        try:
            server.serve_forever()
        finally:
            ectx.close()

    threading.Thread(target=run, daemon=True).start()
    if not started.wait(10):
        raise RuntimeError("vault api did not start")
    server = box["server"]
    return server, server.server_address[1]


def _vault():
    if os.environ.get("TPM_LAB_KUZNYECHIK_TPM") == "1":
        from tpm_lab.inside_vault import InsideVault

        return InsideVault(connect())
    return MeasuredVault(connect())


def main() -> None:
    os.environ.setdefault("TSS2_TCTI", "swtpm:host=127.0.0.1,port=2321")
    os.environ.setdefault("TPM2TOOLS_TCTI", os.environ["TSS2_TCTI"])
    subprocess.run(["start-swtpm"], check=True)
    vault = _vault()
    server = HTTPServer(("0.0.0.0", 8765), make_handler(vault))
    print("vault api listening on 0.0.0.0:8765")
    try:
        server.serve_forever()
    finally:
        vault.ectx.close()


if __name__ == "__main__":
    main()
