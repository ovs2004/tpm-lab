#!/usr/bin/env python3
"""Один блок Кузнечика командой TPM, которую считает libtpms.

Номер 0x0024 локальный: в реестре TCG его нет, и системный tpm2-tss
такой алгоритм не маршалит. Поэтому кадры LoadExternal и EncryptDecrypt2
собраны здесь байтами и уходят в TCTI напрямую. Шифрование выполняет
swtpm, не этот процесс.
"""

from __future__ import annotations

import sys

from tpm2_pytss import TPM2_CAP

from tpm_lab.inside_vault import InsideVault
from tpm_lab.kuznyechik import ALG_CBC, ALG_CFB, ALG_CTR, ALG_ECB, ALG_OFB, RFC_KEY, RFC_PLAIN, crypt_mode
from tpm_lab.kuznyechik_tpm import ALG, crypt_buffer, flush_context, load_external, password_session
from tpm_lab.magma import ALG as MAGMA
from tpm_lab.magma import GOST_CIPHER, GOST_KEY, GOST_PLAIN
from tpm_lab.magma import crypt_mode as magma_mode
from tpm_lab.ops import open_esapi
from tpm_lab.vault import IntegrityError, PolicyRejected

PASS = 0
FAIL = 0


def ok(message: str) -> None:
    global PASS
    print(f"[PASS] {message}")
    PASS += 1


def bad(message: str) -> None:
    global FAIL
    print(f"[FAIL] {message}")
    FAIL += 1


def run_magma() -> bool:
    """Контрольный блок и круговой тест режимов. Счётчик Кузнечика не трогает."""

    passed = 0
    failed = 0

    def yes(message: str) -> None:
        nonlocal passed
        print(f"[PASS] {message}")
        passed += 1

    def no(message: str) -> None:
        nonlocal failed
        print(f"[FAIL] {message}")
        failed += 1

    print("MAGMA INSIDE TPM")
    ectx = open_esapi()
    try:
        _more, data = ectx.get_capability(TPM2_CAP.ALGS, 0, 80)
        found = any(int(item.alg) == MAGMA for item in data.data.algorithms)
    finally:
        ectx.close()
    if found:
        yes(f"GetCapability lists local algorithm id {MAGMA:#06x}")
    else:
        no(f"{MAGMA:#06x} is absent from GetCapability")

    modes = (
        ("CTR", ALG_CTR),
        ("OFB", ALG_OFB),
        ("CBC", ALG_CBC),
        ("CFB", ALG_CFB),
        ("ECB", ALG_ECB),
    )
    try:
        handle = load_external(GOST_KEY, MAGMA)
        try:
            block = crypt_buffer(handle, ALG_ECB, b"", GOST_PLAIN, False, password_session, 8)
            back = crypt_buffer(handle, ALG_ECB, b"", block, True, password_session, 8)
            if block == GOST_CIPHER and back == GOST_PLAIN:
                yes("control block matches GOST R 34.12-2015")
            else:
                no(f"control block {block.hex()}")
            iv = bytes(range(8))
            sample = bytes(range(24))
            for name, mode in modes:
                expect = magma_mode(mode, GOST_KEY, iv, sample)
                cipher = crypt_buffer(handle, mode, iv, sample, False, password_session, 8)
                plain = crypt_buffer(handle, mode, iv, cipher, True, password_session, 8)
                if cipher == expect and plain == sample:
                    yes(f"TPM2_EncryptDecrypt2 {name} matches and round-trips")
                else:
                    no(f"{name} cipher={cipher.hex()} plain_ok={plain == sample}")
        finally:
            flush_context(handle)
        ectx = open_esapi()
        try:
            vault = InsideVault(ectx)
            config = b"service=personnel\nrecord=employee-card\nversion=1\n"
            document = "Карточка сотрудника\nФамилия: Соколова\nТабельный номер: 1042\n".encode()
            bundle = vault.protect(config, document, "magma")
            raw_cipher = __import__("base64").b64decode(bundle["ciphertext"])
            titles = [item["title"] for item in vault.journal]
            if (
                document in raw_cipher
                or "key" in bundle
                or bundle.get("cipher") != "magma"
                or bundle.get("mode") != "ctr"
                or titles[:4] != ["Измерение PCR 16", "Создание ключа", "Шифрование", "Подпись квитанции"]
            ):
                no("magma protect exposed a key or skipped a TPM step")
            else:
                yes("magma protect returns ciphertext from a TPM-created key")
            if vault.open(config, bundle) == document:
                yes("magma open decrypts inside the TPM for the same config")
            else:
                no("magma open returned unexpected bytes")
            try:
                vault.open(b"service=personnel\nrecord=employee-card\nversion=2\n", bundle)
                no("magma wrong config was accepted")
            except PolicyRejected as exc:
                yes(f"magma wrong config is rejected with {exc}")
            damaged = dict(bundle)
            flipped = bytearray(raw_cipher)
            flipped[0] ^= 0x01
            damaged["ciphertext"] = __import__("base64").b64encode(bytes(flipped)).decode()
            try:
                vault.open(config, damaged)
                no("magma tampered ciphertext was accepted")
            except IntegrityError:
                yes("magma tampered ciphertext is rejected")
        finally:
            ectx.close()
    except Exception as exc:
        no(str(exc))

    print("-" * 60)
    print(f"MAGMA PASS checks: {passed}")
    print(f"MAGMA FAIL checks: {failed}")
    ok = failed == 0 and passed == 11
    print("MAGMA INSIDE TPM: PASS" if ok else "MAGMA INSIDE TPM: FAIL")
    return ok


def main() -> int:
    print("KUZNYECHIK INSIDE TPM")
    ectx = open_esapi()
    try:
        _more, data = ectx.get_capability(TPM2_CAP.ALGS, 0, 80)
        found = any(int(item.alg) == ALG for item in data.data.algorithms)
    finally:
        ectx.close()
    if found:
        ok("GetCapability lists local algorithm id 0x0024")
    else:
        bad("0x0024 is absent from GetCapability")

    modes = (
        ("CTR", ALG_CTR),
        ("OFB", ALG_OFB),
        ("CBC", ALG_CBC),
        ("CFB", ALG_CFB),
        ("ECB", ALG_ECB),
    )
    try:
        handle = load_external(RFC_KEY)
        try:
            iv = bytes(range(16))
            for name, mode in modes:
                expect = crypt_mode(mode, RFC_KEY, iv, RFC_PLAIN)
                cipher = crypt_buffer(handle, mode, iv, RFC_PLAIN, False, password_session)
                plain = crypt_buffer(handle, mode, iv, cipher, True, password_session)
                if cipher == expect and plain == RFC_PLAIN:
                    ok(f"TPM2_EncryptDecrypt2 {name} matches and round-trips")
                else:
                    bad(f"{name} cipher={cipher.hex()} plain_ok={plain == RFC_PLAIN}")
        finally:
            flush_context(handle)
        ectx = open_esapi()
        try:
            vault = InsideVault(ectx)
            config = b"service=ledger\nmode=kuznyechik\nversion=1\n"
            document = b"payroll record crosses two kuznyechik blocks"
            bundle = vault.protect(config, document)
            raw_cipher = __import__("base64").b64decode(bundle["ciphertext"])
            if document in raw_cipher or b"sealed_key" in bundle:
                bad("protect exposed the document or a raw key field")
            elif bundle.get("mode") != "ctr":
                bad("service mode is not CTR")
            else:
                ok("protect returns ciphertext from a TPM-created key")
            opened = vault.open(config, bundle)
            if opened == document:
                ok("open decrypts inside the TPM for the same config")
            else:
                bad("open returned unexpected bytes")
            try:
                vault.open(b"service=ledger\nmode=kuznyechik\nversion=2\n", bundle)
                bad("wrong config was accepted")
            except PolicyRejected as exc:
                ok(f"wrong config is rejected with {exc}")
        finally:
            ectx.close()
    except Exception as exc:
        bad(str(exc))

    print("-" * 60)
    print(f"PASS checks: {PASS}")
    print(f"FAIL checks: {FAIL}")
    kuz_ok = FAIL == 0 and PASS == 9
    print("KUZNYECHIK INSIDE TPM: PASS" if kuz_ok else "KUZNYECHIK INSIDE TPM: FAIL")
    mag_ok = run_magma()
    return 0 if kuz_ok and mag_ok else 1


if __name__ == "__main__":
    sys.exit(main())
