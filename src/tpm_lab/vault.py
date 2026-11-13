"""Хранилище документа, ключ которого выпускает только подходящий PCR.

Конфигурация сервиса измеряется в PCR 16. Ключ Кузнечика приходит из
TPM2_GetRandom и сразу запечатывается к этому измерению. По умолчанию
документ шифрует процесс. Образ с Кузнечиком в libtpms подставляет
свою функцию: блок счётчика считает TPM2_EncryptDecrypt2.
Подпись квитанции снимается ключом TPM. Открытый ключ уходит в бандл,
закрытый остаётся в TPM на время подписи и затем сбрасывается.

Два носителя одного сценария:

* ESAPI возвращает переносимые блобы контекста. Их можно отдать клиенту.
* FAPI оставляет запечатанный объект в своём keystore и отдаёт путь.
"""

from __future__ import annotations

import base64
import hashlib
import subprocess
import tempfile
from pathlib import Path

from tpm2_pytss import TSS2_Exception

from tpm_lab.fapi_ops import Fapi, FapiError, reset_pcr16
from tpm_lab.kuznyechik import crypt_ctr
from tpm_lab.ops import (
    SealedBlob,
    exception_rc,
    extend_pcr,
    load_persisted,
    open_esapi,
    random_bytes,
    read_pcr,
    reset_pcr16 as esapi_reset_pcr16,
    seal_persisted,
    sign_message,
    unseal,
)

PCR_INDEX = 16


class VaultError(Exception):
    status = 400
    code = "bad-request"


class PolicyRejected(VaultError):
    status = 403
    code = "pcr-policy"

    def __init__(self, rc: int | None):
        self.rc = rc
        shown = f"{rc:#x}" if rc is not None else "unknown"
        super().__init__(shown)


class IntegrityError(VaultError):
    status = 422
    code = "receipt"


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _unb64(value: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except Exception as exc:
        raise VaultError("blob is not base64") from exc


def _receipt(config: bytes, ciphertext: bytes) -> bytes:
    return hashlib.sha256(config).digest() + hashlib.sha256(ciphertext).digest()


def openssl_accepts(message: bytes, signature: bytes, pem: bytes) -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "msg").write_bytes(message)
        (root / "sig.bin").write_bytes(signature)
        (root / "key.pem").write_bytes(pem)
        result = subprocess.run(
            [
                "openssl",
                "dgst",
                "-sha256",
                "-verify",
                str(root / "key.pem"),
                "-signature",
                str(root / "sig.bin"),
                str(root / "msg"),
            ],
            check=False,
            capture_output=True,
        )
    return result.returncode == 0


class MeasuredVault:
    """ESAPI-реализация. Один контекст обслуживает несколько запросов."""

    def __init__(self, ectx, crypt=None):
        self.ectx = ectx
        self._crypt = crypt or crypt_ctr

    def protect(self, config: bytes, document: bytes) -> dict:
        if not config:
            raise VaultError("config is empty")
        esapi_reset_pcr16(self.ectx)
        extend_pcr(self.ectx, PCR_INDEX, config)
        measurement = read_pcr(self.ectx, PCR_INDEX)
        key = random_bytes(self.ectx, 32)
        iv = random_bytes(self.ectx, 16)
        try:
            ciphertext = self._crypt(key, iv, document)
            sealed = seal_persisted(self.ectx, key, PCR_INDEX)
        finally:
            del key
        signature = sign_message(self.ectx, _receipt(config, ciphertext))
        return {
            "pcr": PCR_INDEX,
            "measurement": measurement.hex(),
            "iv": _b64(iv),
            "ciphertext": _b64(ciphertext),
            "sealed_private": _b64(sealed.private),
            "sealed_public": _b64(sealed.public),
            "parent_context": _b64(sealed.parent_context),
            "signature": _b64(signature.signature),
            "public_pem": signature.public_pem.decode(),
        }

    def open(self, config: bytes, bundle: dict) -> bytes:
        if not config:
            raise VaultError("config is empty")
        try:
            sealed = SealedBlob(
                parent_context=_unb64(bundle["parent_context"]),
                private=_unb64(bundle["sealed_private"]),
                public=_unb64(bundle["sealed_public"]),
            )
            iv = _unb64(bundle["iv"])
            ciphertext = _unb64(bundle["ciphertext"])
            signature = _unb64(bundle["signature"])
            pem = bundle["public_pem"].encode()
        except (KeyError, AttributeError) as exc:
            raise VaultError("bundle is incomplete") from exc
        esapi_reset_pcr16(self.ectx)
        extend_pcr(self.ectx, PCR_INDEX, config)
        primary, handle = load_persisted(self.ectx, sealed)
        try:
            try:
                key = unseal(self.ectx, handle, pcr_index=PCR_INDEX)
            except TSS2_Exception as exc:
                rc = exception_rc(exc)
                if rc is not None and (rc & 0xFFF) in {0x99D, 0x1C4}:
                    raise PolicyRejected(rc) from exc
                raise
        finally:
            self.ectx.flush_context(handle)
            self.ectx.flush_context(primary)
        try:
            document = self._crypt(key, iv, ciphertext)
        finally:
            del key
        if not openssl_accepts(_receipt(config, ciphertext), signature, pem):
            del document
            raise IntegrityError("receipt signature does not match config and ciphertext")
        return document


class FapiVault:
    """Тот же сценарий командами tss2. Объект seal остаётся в keystore FAPI."""

    def __init__(self, fapi: Fapi):
        self.fapi = fapi
        self._seq = 0

    def protect(self, config: bytes, document: bytes) -> dict:
        if not config:
            raise VaultError("config is empty")
        self._seq += 1
        reset_pcr16()
        measurement = self.fapi.extend_pcr(PCR_INDEX, config)
        key = self.fapi.get_random(32)
        iv = self.fapi.get_random(16)
        try:
            ciphertext = crypt_ctr(key, iv, document)
            seal_path = f"HS/SRK/vault{self._seq}"
            self.fapi.seal_to_pcr(
                key,
                measurement,
                seal_path,
                f"/policy/vault{self._seq}",
            )
        finally:
            del key
        signature = self.fapi.sign_message(_receipt(config, ciphertext))
        return {
            "pcr": PCR_INDEX,
            "measurement": measurement.hex(),
            "iv": _b64(iv),
            "ciphertext": _b64(ciphertext),
            "seal_path": seal_path,
            "signature": _b64(signature.signature),
            "public_pem": signature.public_pem.decode(),
        }

    def open(self, config: bytes, bundle: dict) -> bytes:
        if not config:
            raise VaultError("config is empty")
        try:
            iv = _unb64(bundle["iv"])
            ciphertext = _unb64(bundle["ciphertext"])
            signature = _unb64(bundle["signature"])
            pem = bundle["public_pem"].encode()
            seal_path = bundle["seal_path"]
        except (KeyError, AttributeError) as exc:
            raise VaultError("bundle is incomplete") from exc
        reset_pcr16()
        self.fapi.extend_pcr(PCR_INDEX, config)
        try:
            key = self.fapi.unseal(seal_path)
        except FapiError as exc:
            if exc.policy_rejected:
                raise PolicyRejected(0x1C4) from exc
            raise
        try:
            document = crypt_ctr(key, iv, ciphertext)
        finally:
            del key
        if not openssl_accepts(_receipt(config, ciphertext), signature, pem):
            del document
            raise IntegrityError("receipt signature does not match config and ciphertext")
        return document


def expected_measurement(config: bytes) -> bytes:
    """PCR 16 после Reset и одного Extend. Extend кладёт SHA-256(config)."""

    measured = hashlib.sha256(config).digest()
    return hashlib.sha256(bytes(32) + measured).digest()


def connect():
    return open_esapi()
