"""HTTP-доступ к measured vault.

Сервис нужен там, где секрет приложения нельзя держать в файле рядом с
конфигурацией. Клиент передаёт конфигурацию и документ. В ответ приходит
бандл: шифртекст Кузнечика, запечатанный ключ и подпись квитанции.
Повторное открытие с той же конфигурацией возвращает документ. Другая
конфигурация получает отказ policy от TPM.

Запуск внутри образа, где уже поднят swtpm:

    python3 -m tpm_lab.vault_api
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from tpm_lab.vault import IntegrityError, MeasuredVault, PolicyRejected, VaultError, connect

MAX_BODY = 1_000_000
MAX_DOCUMENT = 65_536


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


def make_handler(vault: MeasuredVault):
    class Handler(BaseHTTPRequestHandler):
        server_version = "tpm-lab-vault/1"

        def log_message(self, fmt: str, *args) -> None:
            print(f"[api] {self.address_string()} {fmt % args}")

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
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
            self._send(200, {"tpm": "ok", "random_bytes": 16})

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            try:
                payload = self._read_json()
                if path == "/v1/protect":
                    config = _config_from_request(payload)
                    document = _document_from_request(payload)
                    bundle = vault.protect(config, document)
                    self._send(200, {"bundle": bundle})
                    return
                if path == "/v1/open":
                    config = _config_from_request(payload)
                    bundle = payload.get("bundle")
                    if not isinstance(bundle, dict):
                        raise VaultError("bundle must be an object")
                    document = vault.open(config, bundle)
                    self._send(200, {"document": document.decode()})
                    return
                self._send(404, {"error": "not-found"})
            except PolicyRejected as exc:
                self._send(exc.status, {"error": exc.code, "rc": str(exc)})
            except IntegrityError as exc:
                self._send(exc.status, {"error": exc.code})
            except VaultError as exc:
                self._send(exc.status, {"error": exc.code, "detail": str(exc)})
            except UnicodeDecodeError:
                self._send(422, {"error": "document-is-not-utf8"})
            except Exception as exc:
                self._send(500, {"error": "tpm-error", "detail": str(exc)})

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > MAX_BODY:
                raise VaultError("unexpected body length")
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode())
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise VaultError("body is not json") from exc
            if not isinstance(payload, dict):
                raise VaultError("body must be a json object")
            return payload

        def _send(self, status: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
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
