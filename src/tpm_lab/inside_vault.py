"""Хранилище, в котором ключ создаёт TPM и наружу не отдаёт.

Документ уходит в TPM2_EncryptDecrypt2. Шифр запроса — Кузнечик или
Магма, режим по умолчанию CTR. Открыть документ можно только политикой
PCR 16 на ту же конфигурацию. В бандле лежат завёрнутый объект ключа,
IV и шифртекст. Сырых 32 байт ключа там нет.
"""

from __future__ import annotations

from tpm2_pytss import TPMS_CONTEXT

from tpm_lab.kuznyechik import ALG_CTR
from tpm_lab.kuznyechik_tpm import ALG as KUZNYECHIK_ALG
from tpm_lab.kuznyechik_tpm import create_key, crypt_buffer, flush_context, load_key, policy_session_auth
from tpm_lab.magma import ALG as MAGMA_ALG
from tpm_lab.magma import BLOCK as MAGMA_BLOCK
from tpm_lab.ops import _create_primary, _policy_pcr_digest, random_bytes, read_pcr, sign_message
from tpm_lab.ops import reset_pcr16 as esapi_reset_pcr16
from tpm_lab.ops import extend_pcr
from tpm_lab.vault import IntegrityError, PolicyRejected, VaultError, _b64, _receipt, _unb64, openssl_accepts

PCR_INDEX = 16

CIPHERS = {
    "kuznyechik": {"alg": KUZNYECHIK_ALG, "block": 16},
    "magma": {"alg": MAGMA_ALG, "block": MAGMA_BLOCK},
}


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


def _cipher(name: str) -> tuple[str, dict]:
    if name not in CIPHERS:
        raise VaultError("cipher must be kuznyechik or magma")
    return name, CIPHERS[name]


class InsideVault:
    supports_magma = True

    def __init__(self, ectx):
        self.ectx = ectx
        self.journal: list[dict] = []

    def protect(self, config: bytes, document: bytes, cipher: str = "kuznyechik") -> dict:
        if not config:
            raise VaultError("config is empty")
        name, spec = _cipher(cipher)
        self.journal = []
        private, public, parent_context, measurement = self._measure_and_create(config, spec["alg"])
        self._step(
            "Измерение PCR 16",
            "TPM2_PCR_Reset, TPM2_PCR_Extend, TPM2_PCR_Read",
            "0x00000000",
            f"PCR 16 = {measurement.hex()}",
        )
        self._step(
            "Создание ключа",
            "TPM2_Create",
            "0x00000000",
            f"алгоритм {spec['alg']:#06x}, ключ 256 бит, sensitive.data пустой. "
            f"private {len(private)} байт, public {len(public)} байт. Сырых 32 байт ключа нет.",
        )
        iv = random_bytes(self.ectx, spec["block"])
        ciphertext = self._apply(parent_context, private, public, iv, document, False, spec["block"])
        self._step(
            "Шифрование",
            "TPM2_EncryptDecrypt2",
            "0x00000000",
            f"{name}, CTR, блок {spec['block']} байт, на входе {len(document)} байт, на выходе {len(ciphertext)} байт",
        )
        signature = sign_message(self.ectx, _receipt(config, ciphertext))
        self._step(
            "Подпись квитанции",
            "TPM2_Sign",
            "0x00000000",
            f"RSASSA SHA-256, подпись {len(signature.signature)} байт",
        )
        return {
            "cipher": name,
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
        name = bundle.get("cipher", "kuznyechik")
        if not isinstance(name, str):
            raise VaultError("cipher must be kuznyechik or magma")
        _chosen, spec = _cipher(name)
        self.journal = []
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
        measurement = read_pcr(self.ectx, PCR_INDEX)
        self._step(
            "Измерение PCR 16",
            "TPM2_PCR_Reset, TPM2_PCR_Extend, TPM2_PCR_Read",
            "0x00000000",
            f"PCR 16 = {measurement.hex()}",
        )
        try:
            document = self._apply(parent_context, private, public, iv, ciphertext, True, spec["block"])
        except RuntimeError as exc:
            rc = _rc_of(exc)
            shown = f"{rc:#x}" if rc is not None else "unknown"
            self._step("Расшифрование", "TPM2_EncryptDecrypt2", shown, "команда отклонена")
            if rc is not None and (rc & 0xFF) == 0x9D:
                raise PolicyRejected(rc) from exc
            raise
        self._step(
            "Расшифрование",
            "TPM2_EncryptDecrypt2",
            "0x00000000",
            f"{name}, CTR, на выходе {len(document)} байт",
        )
        if not openssl_accepts(_receipt(config, ciphertext), signature, pem):
            self._step(
                "Проверка квитанции",
                "проверка подписи квитанции",
                "не сошлась",
                "подпись не сходится с конфигурацией и шифртекстом",
            )
            raise IntegrityError("receipt signature does not match config and ciphertext")
        self._step(
            "Проверка квитанции",
            "проверка подписи квитанции",
            "совпала",
            "квитанция совпала с конфигурацией и шифртекстом",
        )
        return document

    def _step(self, title: str, command: str, rc: str, detail: str) -> None:
        self.journal.append(
            {"title": title, "command": command, "rc": rc, "detail": detail}
        )

    def _measure_and_create(self, config: bytes, alg: int):
        esapi_reset_pcr16(self.ectx)
        extend_pcr(self.ectx, PCR_INDEX, config)
        measurement = read_pcr(self.ectx, PCR_INDEX)
        policy = _policy_pcr_digest(self.ectx, PCR_INDEX)
        primary = _create_primary(self.ectx)
        try:
            parent = int(self.ectx.tr_get_tpm_handle(primary))
            private, public = create_key(parent, policy, alg)
            saved = bytes(self.ectx.context_save(primary).marshal())
        finally:
            self.ectx.flush_context(primary)
        return private, public, saved, measurement

    def _apply(self, parent_context, private, public, iv, data, decrypt: bool, block: int) -> bytes:
        context, _rest = TPMS_CONTEXT.unmarshal(parent_context)
        primary = self.ectx.context_load(context)
        handle = None
        try:
            parent = int(self.ectx.tr_get_tpm_handle(primary))
            handle = load_key(parent, private, public)
            return crypt_buffer(handle, ALG_CTR, iv, data, decrypt, policy_session_auth, block)
        finally:
            if handle is not None:
                try:
                    flush_context(handle)
                except Exception:
                    pass
            self.ectx.flush_context(primary)
