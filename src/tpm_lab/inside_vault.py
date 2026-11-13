"""Хранилище, в котором ключ Кузнечика создаёт TPM и наружу не отдаёт.

Документ уходит в TPM2_EncryptDecrypt2 в режиме CTR. Открыть его можно
только политикой PCR 16 на ту же конфигурацию. В бандле лежат завёрнутый
объект ключа, IV и шифртекст.
"""

from __future__ import annotations

from tpm2_pytss import TPMS_CONTEXT

from tpm_lab.kuznyechik import ALG_CTR
from tpm_lab.kuznyechik_tpm import create_key, crypt_buffer, flush_context, load_key, policy_session_auth
from tpm_lab.ops import _create_primary, _policy_pcr_digest, random_bytes, read_pcr, sign_message
from tpm_lab.ops import reset_pcr16 as esapi_reset_pcr16
from tpm_lab.ops import extend_pcr
from tpm_lab.vault import IntegrityError, PolicyRejected, VaultError, _b64, _receipt, _unb64, openssl_accepts

PCR_INDEX = 16


def _rc_of(exc: BaseException) -> int | None:
    text = str(exc)
    mark = "rc="
    if mark not in text:
        return None
    token = text.split(mark, 1)[1].split()[0]
    try:
        return int(token, 16)
    except ValueError:
        return None


class InsideVault:
    def __init__(self, ectx):
        self.ectx = ectx

    def protect(self, config: bytes, document: bytes) -> dict:
        if not config:
            raise VaultError("config is empty")
        private, public, parent_context, measurement = self._measure_and_create(config)
        iv = random_bytes(self.ectx, 16)
        ciphertext = self._apply(parent_context, private, public, iv, document, False)
        signature = sign_message(self.ectx, _receipt(config, ciphertext))
        return {
            "cipher": "kuznyechik",
            "mode": "ctr",
            "pcr": PCR_INDEX,
            "measurement": measurement.hex(),
            "iv": _b64(iv),
            "ciphertext": _b64(ciphertext),
            "sealed_private": _b64(private),
            "sealed_public": _b64(public),
            "parent_context": _b64(parent_context),
            "signature": _b64(signature.signature),
            "public_pem": signature.public_pem.decode(),
        }

    def open(self, config: bytes, bundle: dict) -> bytes:
        if not config:
            raise VaultError("config is empty")
        try:
            private = _unb64(bundle["sealed_private"])
            public = _unb64(bundle["sealed_public"])
            parent_context = _unb64(bundle["parent_context"])
            iv = _unb64(bundle["iv"])
            ciphertext = _unb64(bundle["ciphertext"])
            signature = _unb64(bundle["signature"])
            pem = bundle["public_pem"].encode()
        except (KeyError, AttributeError) as exc:
            raise VaultError("bundle is incomplete") from exc
        esapi_reset_pcr16(self.ectx)
        extend_pcr(self.ectx, PCR_INDEX, config)
        try:
            document = self._apply(parent_context, private, public, iv, ciphertext, True)
        except RuntimeError as exc:
            rc = _rc_of(exc)
            if rc is not None and (rc & 0xFF) == 0x9D:
                raise PolicyRejected(rc) from exc
            raise
        if not openssl_accepts(_receipt(config, ciphertext), signature, pem):
            raise IntegrityError("receipt signature does not match config and ciphertext")
        return document

    def _measure_and_create(self, config: bytes):
        esapi_reset_pcr16(self.ectx)
        extend_pcr(self.ectx, PCR_INDEX, config)
        measurement = read_pcr(self.ectx, PCR_INDEX)
        policy = _policy_pcr_digest(self.ectx, PCR_INDEX)
        primary = _create_primary(self.ectx)
        try:
            parent = int(self.ectx.tr_get_tpm_handle(primary))
            private, public = create_key(parent, policy)
            saved = bytes(self.ectx.context_save(primary).marshal())
        finally:
            self.ectx.flush_context(primary)
        return private, public, saved, measurement

    def _apply(self, parent_context, private, public, iv, data, decrypt: bool) -> bytes:
        context, _rest = TPMS_CONTEXT.unmarshal(parent_context)
        primary = self.ectx.context_load(context)
        handle = None
        try:
            parent = int(self.ectx.tr_get_tpm_handle(primary))
            handle = load_key(parent, private, public)
            return crypt_buffer(handle, ALG_CTR, iv, data, decrypt, policy_session_auth)
        finally:
            if handle is not None:
                try:
                    flush_context(handle)
                except Exception:
                    pass
            self.ectx.flush_context(primary)
