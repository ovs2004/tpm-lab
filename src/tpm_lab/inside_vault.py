"""Хранилище, в котором ключ создаёт TPM и наружу не отдаёт.

Документ уходит в TPM2_EncryptDecrypt2. Шифр запроса — Кузнечик или
Магма, режим — CTR, OFB, CBC, CFB или ECB. Открыть документ можно только
политикой PCR 16 на ту же конфигурацию. В бандле лежат завёрнутый объект
ключа, IV и шифртекст. Сырых 32 байт ключа там нет. Квитанция покрывает
конфигурацию, шифртекст, имя шифра и режим.
"""

from __future__ import annotations

import hashlib

from tpm2_pytss import TPMS_CONTEXT

from tpm_lab.kuznyechik import ALG_CBC, ALG_CFB, ALG_CTR, ALG_ECB, ALG_OFB
from tpm_lab.kuznyechik_tpm import ALG as KUZNYECHIK_ALG
from tpm_lab.kuznyechik_tpm import create_key, crypt_buffer, flush_context, load_key, policy_session_auth
from tpm_lab.magma import ALG as MAGMA_ALG
from tpm_lab.magma import BLOCK as MAGMA_BLOCK
from tpm_lab.ops import _create_primary, _policy_pcr_digest, random_bytes, read_pcr, sign_message
from tpm_lab.ops import reset_pcr16 as esapi_reset_pcr16
from tpm_lab.ops import extend_pcr
from tpm_lab.present import pad, unpad
from tpm_lab.vault import IntegrityError, PolicyRejected, VaultError, _b64, _receipt, _unb64, openssl_accepts

PCR_INDEX = 16

CIPHERS = {
    "kuznyechik": {"alg": KUZNYECHIK_ALG, "block": 16},
    "magma": {"alg": MAGMA_ALG, "block": MAGMA_BLOCK},
}

MODES = {
    "ctr": ALG_CTR,
    "ofb": ALG_OFB,
    "cbc": ALG_CBC,
    "cfb": ALG_CFB,
    "ecb": ALG_ECB,
}

PADDED = {"cbc", "ecb"}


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


def _mode(name: str) -> tuple[str, int]:
    if not isinstance(name, str) or name not in MODES:
        raise VaultError("mode must be ctr, ofb, cbc, cfb or ecb")
    return name, MODES[name]


def _bound(config: bytes, ciphertext: bytes, cipher: str, mode: str) -> bytes:
    return _receipt(config, ciphertext) + hashlib.sha256(f"{cipher}:{mode}".encode()).digest()


class InsideVault:
    supports_magma = True

    def __init__(self, ectx):
        self.ectx = ectx
        self.journal: list[dict] = []

    def protect(
        self,
        config: bytes,
        document: bytes,
        cipher: str = "kuznyechik",
        mode: str = "ctr",
    ) -> dict:
        if not config:
            raise VaultError("config is empty")
        name, spec = _cipher(cipher)
        mode_name, mode_id = _mode(mode)
        self.journal = []
        private, public, parent_context, measurement = self._measure_and_create(config, spec["alg"])
        self._step(
            "Измерение PCR 16",
            "TPM2_PCR_Reset, TPM2_PCR_Extend, TPM2_PCR_Read",
            "0x00000000",
            "Конфигурация измерена в PCR 16.",
        )
        self._step(
            "Создание ключа",
            "TPM2_Create",
            "0x00000000",
            "Ключ создан внутри модуля. Сырых 32 байт в ответе нет.",
        )
        iv = b"" if mode_name == "ecb" else random_bytes(self.ectx, spec["block"])
        payload = pad(document, spec["block"]) if mode_name in PADDED else document
        ciphertext = self._apply(
            parent_context, private, public, iv, payload, False, mode_id, spec["block"]
        )
        self._step(
            "Шифрование",
            "TPM2_EncryptDecrypt2",
            "0x00000000",
            f"Документ зашифрован, {name}, режим {mode_name.upper()}. "
            f"На входе {len(document)} байт, на выходе {len(ciphertext)} байт.",
        )
        signature = sign_message(self.ectx, _bound(config, ciphertext, name, mode_name))
        self._step(
            "Подпись квитанции",
            "TPM2_Sign",
            "0x00000000",
            "Квитанция подписана ключом модуля.",
        )
        return {
            "cipher": name,
            "mode": mode_name,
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
        mode_name, mode_id = _mode(bundle.get("mode", "ctr"))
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
        if mode_name != "ecb" and len(iv) != spec["block"]:
            raise VaultError("iv length does not match the block")
        esapi_reset_pcr16(self.ectx)
        extend_pcr(self.ectx, PCR_INDEX, config)
        read_pcr(self.ectx, PCR_INDEX)
        self._step(
            "Измерение PCR 16",
            "TPM2_PCR_Reset, TPM2_PCR_Extend, TPM2_PCR_Read",
            "0x00000000",
            "Конфигурация измерена в PCR 16.",
        )
        try:
            document = self._apply(
                parent_context, private, public, iv, ciphertext, True, mode_id, spec["block"]
            )
        except RuntimeError as exc:
            rc = _rc_of(exc)
            shown = f"{rc:#x}" if rc is not None else "unknown"
            self._step(
                "Расшифрование",
                "TPM2_EncryptDecrypt2",
                shown,
                "Модуль отклонил команду.",
            )
            if rc is not None and (rc & 0xFF) == 0x9D:
                raise PolicyRejected(rc) from exc
            raise
        if not openssl_accepts(_bound(config, ciphertext, name, mode_name), signature, pem):
            self._step(
                "Проверка квитанции",
                "проверка подписи квитанции",
                "не сошлась",
                "Квитанция не сходится с конфигурацией и шифртекстом.",
            )
            raise IntegrityError("receipt signature does not match config and ciphertext")
        if mode_name in PADDED:
            try:
                document = unpad(document, spec["block"])
            except ValueError as exc:
                raise VaultError("padded block is broken") from exc
        self._step(
            "Расшифрование",
            "TPM2_EncryptDecrypt2",
            "0x00000000",
            f"Документ расшифрован, {name}, режим {mode_name.upper()}. На выходе {len(document)} байт.",
        )
        self._step(
            "Проверка квитанции",
            "проверка подписи квитанции",
            "совпала",
            "Квитанция совпала с конфигурацией и шифртекстом.",
        )
        return document

    def verdict(self, config: bytes, document: bytes, bundle: dict) -> list[dict]:
        """Четыре факта после закрытия. Журнал закрытия сохраняется."""

        saved = list(self.journal)
        try:
            return [
                self._key_absent(document, bundle),
                self._local_miss(document, bundle),
                self._module_restores(config, document, bundle),
                self._foreign_config(config, bundle),
            ]
        finally:
            self.journal = saved

    def _key_absent(self, document: bytes, bundle: dict) -> dict:
        try:
            private = _unb64(bundle["sealed_private"])
            ciphertext = _unb64(bundle["ciphertext"])
        except (KeyError, ValueError):
            return {"ok": False, "text": "Бандл неполный, границу ключа не проверить."}
        ok = (
            "key" not in bundle
            and "raw_key" not in bundle
            and len(private) > 32
            and document not in ciphertext
        )
        return {
            "ok": ok,
            "text": "В бандле нет сырых 32 байт ключа, документ в шифртексте не лежит открытым текстом.",
        }

    def _local_miss(self, document: bytes, bundle: dict) -> dict:
        text = "Без ключа модуля документ не собирается."
        try:
            plain = self._local_open(bundle)
        except Exception:
            return {"ok": True, "text": text}
        return {"ok": plain != document, "text": text}

    def _local_open(self, bundle: dict) -> bytes:
        name, spec = _cipher(bundle.get("cipher", "kuznyechik"))
        mode_name, mode_id = _mode(bundle.get("mode", "ctr"))
        iv = _unb64(bundle["iv"])
        ciphertext = _unb64(bundle["ciphertext"])
        if name == "magma":
            from tpm_lab.magma import crypt_mode
        else:
            from tpm_lab.kuznyechik import crypt_mode
        plain = crypt_mode(mode_id, bytes(32), iv, ciphertext, decrypt=True)
        if mode_name in PADDED:
            plain = unpad(plain, spec["block"])
        return plain

    def _module_restores(self, config: bytes, document: bytes, bundle: dict) -> dict:
        text = "Модуль восстановил документ."
        try:
            opened = self.open(config, bundle)
        except Exception:
            return {"ok": False, "text": text}
        return {"ok": opened == document, "text": text}

    def _foreign_config(self, config: bytes, bundle: dict) -> dict:
        text = "Чужая конфигурация отвергнута модулем."
        other = config if config.endswith(b"\n") else config + b"\n"
        other += b"probe=1\n"
        try:
            self.open(other, bundle)
        except PolicyRejected as exc:
            shown = f"{exc.rc:#x}" if exc.rc is not None else ""
            return {"ok": True, "text": text, "rc": shown}
        except Exception:
            return {"ok": False, "text": text}
        return {"ok": False, "text": text}

    def _step(self, title: str, command: str, rc: str, phrase: str) -> None:
        self.journal.append(
            {
                "title": title,
                "command": command,
                "rc": rc,
                "detail": phrase,
                "phrase": phrase,
            }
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

    def _apply(
        self,
        parent_context,
        private,
        public,
        iv,
        data,
        decrypt: bool,
        mode: int,
        block: int,
    ) -> bytes:
        context, _rest = TPMS_CONTEXT.unmarshal(parent_context)
        primary = self.ectx.context_load(context)
        handle = None
        try:
            parent = int(self.ectx.tr_get_tpm_handle(primary))
            handle = load_key(parent, private, public)
            return crypt_buffer(handle, mode, iv, data, decrypt, policy_session_auth, block)
        finally:
            if handle is not None:
                try:
                    flush_context(handle)
                except Exception:
                    pass
            self.ectx.flush_context(primary)
