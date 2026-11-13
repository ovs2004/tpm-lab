#!/usr/bin/env python3
"""Практический прогон: measured vault на ESAPI, FAPI и HTTP."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

from tpm2_pytss import TPM2_PT

from tpm_lab.fapi_ops import Fapi, FapiError
from tpm_lab.kuznyechik import (
    CTR_SAMPLE_CIPHER,
    CTR_SAMPLE_IV,
    CTR_SAMPLE_PLAIN,
    RFC_CIPHER,
    crypt_ctr,
    rfc_vector_matches,
)
from tpm_lab.kuznyechik import RFC_KEY
from tpm_lab.ops import open_esapi, read_property_text
from tpm_lab.vault import (
    FapiVault,
    IntegrityError,
    MeasuredVault,
    PolicyRejected,
    openssl_accepts,
    expected_measurement,
)
from tpm_lab.vault_api import serve_background

PASS = 0
FAIL = 0
CONFIG = b"service=ledger\nmode=kuznyechik\nversion=1\n"
OTHER = b"service=ledger\nmode=kuznyechik\nversion=2\n"
DOCUMENT = "payroll record 2026-10".encode()


def line() -> None:
    print("-" * 60)


def ok(message: str) -> None:
    global PASS
    print(f"[PASS] {message}")
    PASS += 1


def bad(message: str) -> None:
    global FAIL
    print(f"[FAIL] {message}")
    FAIL += 1


def restart_swtpm() -> None:
    subprocess.run(["start-swtpm"], check=True)


def check_cipher() -> None:
    line()
    print("[cipher] Python and C Kuznyechik")
    if rfc_vector_matches():
        ok(f"Python RFC 7801 vector matches {RFC_CIPHER.hex()}")
    else:
        bad("Python RFC 7801 vector failed")
    if crypt_ctr(RFC_KEY, CTR_SAMPLE_IV, CTR_SAMPLE_PLAIN) == CTR_SAMPLE_CIPHER:
        ok("Python CTR sample matches the shared vector")
    else:
        bad("Python CTR sample drifted")
    if crypt_ctr(RFC_KEY, CTR_SAMPLE_IV, CTR_SAMPLE_CIPHER) != CTR_SAMPLE_PLAIN:
        bad("Python CTR did not round-trip the sample")
    else:
        ok("Python CTR round-trip")
    binary = subprocess.run(["kuznyechik-test"], check=False, capture_output=True, text=True)
    print(binary.stdout.strip())
    if binary.returncode == 0 and CTR_SAMPLE_CIPHER.hex() in binary.stdout:
        ok("C Kuznyechik matches RFC 7801 and the same CTR sample")
    else:
        bad(f"C Kuznyechik failed: {binary.stderr.strip() or binary.stdout.strip()}")


def check_esapi() -> None:
    line()
    print("[ESAPI] discovery and measured vault")
    ectx = open_esapi()
    try:
        family = read_property_text(ectx, int(TPM2_PT.FAMILY_INDICATOR))
        vendor = read_property_text(ectx, int(TPM2_PT.MANUFACTURER))
        print(f"family={family} manufacturer={vendor}")
        if family == "2.0" and vendor == "IBM":
            ok("ESAPI GetCapability reports family 2.0 and manufacturer IBM")
        else:
            bad(f"unexpected TPM identity: {family} {vendor}")
        vault = MeasuredVault(ectx)
        bundle = vault.protect(CONFIG, DOCUMENT)
        print(f"measurement={bundle['measurement']}")
        if bundle["measurement"] == expected_measurement(CONFIG).hex():
            ok("sealed key is bound to an independently computed PCR")
        else:
            bad("PCR measurement does not match the independent hash")
        if vault.open(CONFIG, bundle) == DOCUMENT:
            ok("ESAPI vault opens the document for the same config")
        else:
            bad("ESAPI vault returned a different document")
        try:
            vault.open(OTHER, bundle)
        except PolicyRejected as exc:
            print(f"ESAPI wrong config rc={exc}")
            if exc.rc is not None and (exc.rc & 0xFFF) == 0x99D:
                ok("ESAPI wrong config is rejected with 0x99D")
            else:
                bad(f"ESAPI wrong config failed with {exc}")
        else:
            bad("ESAPI wrong config released the document")
        tampered = dict(bundle)
        raw = bytearray(__import__("base64").b64decode(tampered["ciphertext"]))
        raw[0] ^= 0x01
        tampered["ciphertext"] = __import__("base64").b64encode(bytes(raw)).decode()
        try:
            vault.open(CONFIG, tampered)
        except IntegrityError:
            ok("ESAPI vault refuses a ciphertext that breaks the TPM receipt")
        else:
            bad("tampered ciphertext was returned")
    finally:
        ectx.close()


def check_fapi() -> None:
    line()
    print("[FAPI] random, PCR, sign, vault")
    fapi = Fapi()
    try:
        sample = fapi.get_random(32)
        print(f"random_len={len(sample)}")
        if len(sample) == 32 and sample != bytes(32):
            ok("FAPI GetRandom returned 32 bytes")
        else:
            bad("FAPI GetRandom failed")
        from tpm_lab.fapi_ops import reset_pcr16

        reset_pcr16()
        measurement = fapi.extend_pcr(16, CONFIG)
        print(f"fapi_measurement={measurement.hex()}")
        if measurement == expected_measurement(CONFIG):
            ok("FAPI PCR Extend matches the same independent hash as ESAPI")
        else:
            bad("FAPI PCR value differs from the ESAPI measurement rule")
        message = b"vault receipt"
        signature = fapi.sign_message(message)
        try:
            fapi.verify_signature(message, signature)
            ok("FAPI VerifySignature accepts the TPM signature")
        except FapiError as exc:
            bad(f"FAPI verify rejected a fresh signature: {exc}")
        if openssl_accepts(message, signature.signature, signature.public_pem):
            ok("OpenSSL accepts the FAPI signature")
        else:
            bad("OpenSSL rejected the FAPI signature")
        broken = type(signature)(
            signature=bytes([signature.signature[0] ^ 0x01]) + signature.signature[1:],
            public_pem=signature.public_pem,
            digest=signature.digest,
        )
        try:
            fapi.verify_signature(message, broken)
        except FapiError as exc:
            if "unrecognized option" in str(exc):
                bad(f"FAPI verify flags are wrong: {exc}")
            else:
                print(f"FAPI tampered signature: {exc}")
                ok("FAPI VerifySignature rejects a tampered signature")
        else:
            bad("FAPI accepted a tampered signature")
        vault = FapiVault(fapi)
        bundle = vault.protect(CONFIG, DOCUMENT)
        print("calls:")
        for call in fapi.calls:
            print(f"  {call}")
        if vault.open(CONFIG, bundle) == DOCUMENT:
            ok("FAPI vault opens the document for the same config")
        else:
            bad("FAPI vault returned a different document")
        try:
            vault.open(OTHER, bundle)
        except PolicyRejected as exc:
            print(f"FAPI wrong config rc={exc}")
            ok("FAPI wrong config is rejected before the document is returned")
        else:
            bad("FAPI wrong config released the document")
        tampered = dict(bundle)
        raw = bytearray(__import__("base64").b64decode(tampered["ciphertext"]))
        raw[-1] ^= 0x5A
        tampered["ciphertext"] = __import__("base64").b64encode(bytes(raw)).decode()
        try:
            vault.open(CONFIG, tampered)
        except IntegrityError:
            ok("FAPI vault refuses a ciphertext that breaks the TPM receipt")
        else:
            bad("FAPI returned a tampered document")
    finally:
        fapi.close()


def _post(port: int, path: str, payload: dict) -> tuple[int, dict]:
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def check_http() -> None:
    line()
    print("[HTTP] /v1/protect and /v1/open")
    server = None
    try:
        server, port = serve_background()
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/health", timeout=10) as response:
            status = response.status
            health = json.loads(response.read().decode())
        print(f"health={health}")
        if status == 200 and health.get("tpm") == "ok":
            ok("GET /v1/health sees the TPM")
        else:
            bad("health endpoint did not see the TPM")
        status, protected = _post(
            port,
            "/v1/protect",
            {"config": CONFIG.decode(), "document": DOCUMENT.decode()},
        )
        if status != 200 or "bundle" not in protected:
            bad(f"protect failed: {status} {protected}")
            return
        if DOCUMENT.decode() in json.dumps(protected):
            bad("protect response contains the plaintext document")
        else:
            ok("protect response keeps the document only as ciphertext")
        status, opened = _post(
            port,
            "/v1/open",
            {"config": CONFIG.decode(), "bundle": protected["bundle"]},
        )
        if status == 200 and opened.get("document") == DOCUMENT.decode():
            ok("POST /v1/open returns the document for the measured config")
        else:
            bad(f"open failed: {status} {opened}")
        status, rejected = _post(
            port,
            "/v1/open",
            {"config": OTHER.decode(), "bundle": protected["bundle"]},
        )
        print(f"http wrong config {status} {rejected}")
        if status == 403 and rejected.get("error") == "pcr-policy":
            ok("POST /v1/open maps a TPM policy rejection to HTTP 403")
        else:
            bad(f"wrong config was not a policy rejection: {status} {rejected}")
    finally:
        if server is not None:
            server.shutdown()


def main() -> int:
    os.environ.setdefault("TSS2_TCTI", "swtpm:host=127.0.0.1,port=2321")
    os.environ["TPM2TOOLS_TCTI"] = os.environ["TSS2_TCTI"]
    print("MEASURED VAULT")
    restart_swtpm()
    check_cipher()
    check_esapi()
    restart_swtpm()
    try:
        check_fapi()
    except FapiError as exc:
        bad(f"FAPI call failed: {exc}")
    restart_swtpm()
    check_http()
    line()
    print(f"PASS checks: {PASS}")
    print(f"FAIL checks: {FAIL}")
    if FAIL == 0 and PASS > 0:
        print("MEASURED VAULT: PASS")
        return 0
    print("MEASURED VAULT: FAIL")
    return 1


if __name__ == "__main__":
    sys.exit(main())
