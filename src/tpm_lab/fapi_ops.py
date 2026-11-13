"""Операции FAPI через tss2.

На Ubuntu 24.04 модуль ``tpm2_pytss.FAPI`` не импортируется: пакет собран
без привязки к установленной ``libtss2-fapi``. Команды ``tss2`` вызывают
ту же библиотеку. Session и flush остаются внутри неё.

У FAPI нет аналога ``TPM2_Hash`` и ``GetCapability``. Эти две операции
остаются на ESAPI. Сброса PCR у ``tss2`` тоже нет: для PCR 16 стенд
вызывает ``tpm2_pcrreset``.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from tpm_lab.ops import Signature


class FapiError(RuntimeError):
    def __init__(self, step: str, result: subprocess.CompletedProcess[str]):
        text = (result.stderr or result.stdout or "").strip()
        super().__init__(f"{step} failed: {text}")
        self.step = step
        self.returncode = result.returncode
        self.text = text

    @property
    def policy_rejected(self) -> bool:
        lowered = self.text.lower()
        return "0x000001c4" in lowered or "0x1c4" in lowered or "0x99d" in lowered


def reset_pcr16() -> None:
    """FAPI не сбрасывает PCR. Для лабораторного регистра 16 это tpm2-tools."""

    env = os.environ.copy()
    tcti = env.get("TSS2_TCTI")
    if tcti and "TPM2TOOLS_TCTI" not in env:
        env["TPM2TOOLS_TCTI"] = tcti
    result = subprocess.run(
        ["tpm2_pcrreset", "16"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0:
        raise FapiError("pcrreset", result)


class Fapi:
    def __init__(self, root: Path | None = None):
        if shutil.which("tss2") is None:
            raise RuntimeError("tss2 is not installed")
        self._owned = root is None
        self._tmp = tempfile.TemporaryDirectory(prefix="fapi-ops-") if root is None else None
        self.root = Path(root) if root is not None else Path(self._tmp.name)  # type: ignore[union-attr]
        self.config = _write_config(self.root)
        self.calls: list[str] = []
        self._provisioned = False
        self._sign_path: str | None = None

    def close(self) -> None:
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def provision(self) -> None:
        if self._provisioned:
            return
        self._call("provision")
        self._provisioned = True

    def get_random(self, n: int) -> bytes:
        self.provision()
        target = self.root / "random.bin"
        self._call("getrandom", f"--numBytes={n}", f"--data={target}", "--force")
        data = target.read_bytes()
        target.unlink(missing_ok=True)
        if len(data) < n:
            raise RuntimeError(f"tss2 getrandom returned {len(data)} bytes, expected {n}")
        return data[:n]

    def read_pcr(self, index: int = 16) -> bytes:
        self.provision()
        target = self.root / f"pcr{index}.bin"
        self._call("pcrread", f"--pcrIndex={index}", f"--pcrValue={target}")
        data = target.read_bytes()
        target.unlink(missing_ok=True)
        return _as_digest(data)

    def extend_pcr(self, index: int, measurement: bytes) -> bytes:
        self.provision()
        payload = self.root / "extend.bin"
        payload.write_bytes(measurement)
        self._call("pcrextend", f"--pcr={index}", f"--data={payload}")
        payload.unlink(missing_ok=True)
        return self.read_pcr(index)

    def sign_message(self, message: bytes, path: str = "HS/SRK/vaultsign") -> Signature:
        self.provision()
        if self._sign_path != path:
            self._call(
                "createkey",
                f"--path={path}",
                "--type=sign,noDa",
                "--authValue=",
            )
            self._sign_path = path
        digest = hashlib.sha256(message).digest()
        digest_path = self.root / "digest.bin"
        signature_path = self.root / "signature.bin"
        public_path = self.root / "sign.pem"
        digest_path.write_bytes(digest)
        self._call(
            "sign",
            f"--keyPath={path}",
            "--padding=RSA_SSA",
            f"--digest={digest_path}",
            f"--signature={signature_path}",
            f"--publicKey={public_path}",
            "--force",
        )
        signature = signature_path.read_bytes()
        pem = public_path.read_bytes()
        digest_path.unlink(missing_ok=True)
        signature_path.unlink(missing_ok=True)
        public_path.unlink(missing_ok=True)
        return Signature(signature=signature, public_pem=pem, digest=digest)

    def verify_signature(self, message: bytes, signature: Signature, path: str = "HS/SRK/vaultsign") -> None:
        digest_path = self.root / "verify-digest.bin"
        signature_path = self.root / "verify-signature.bin"
        digest_path.write_bytes(hashlib.sha256(message).digest())
        signature_path.write_bytes(signature.signature)
        try:
            # Эта сборка tss2 проверяет подпись ключом из keystore.
            # Параметров --padding и --publicKey у verifysignature нет.
            self._call(
                "verifysignature",
                f"--keyPath={path}",
                f"--digest={digest_path}",
                f"--signature={signature_path}",
            )
        finally:
            digest_path.unlink(missing_ok=True)
            signature_path.unlink(missing_ok=True)

    def seal_to_pcr(self, secret: bytes, digest: bytes, path: str, policy_path: str) -> None:
        self.provision()
        policy = self.root / "policy.json"
        data = self.root / "seal-secret.bin"
        policy.write_text(_policy_json(digest), encoding="utf-8")
        data.write_bytes(secret)
        self._call("import", f"--path={policy_path}", f"--importData={policy}")
        self._call(
            "createseal",
            f"--path={path}",
            f"--policyPath={policy_path}",
            "--authValue=",
            f"--data={data}",
        )
        data.unlink(missing_ok=True)

    def unseal(self, path: str) -> bytes:
        target = self.root / "unsealed.bin"
        self._call("unseal", f"--path={path}", f"--data={target}")
        data = target.read_bytes()
        target.unlink(missing_ok=True)
        return data

    def _call(self, *args: str) -> subprocess.CompletedProcess[str]:
        shown = []
        for arg in args:
            name, sep, _value = arg.partition("=")
            if sep and name in {
                "--importData",
                "--data",
                "--digest",
                "--signature",
                "--publicKey",
            }:
                shown.append(name + "=<file>")
            else:
                shown.append(arg)
        self.calls.append("tss2 " + " ".join(shown))
        env = os.environ.copy()
        env["TSS2_FAPICONF"] = str(self.config)
        result = subprocess.run(
            ["tss2", *args],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
        if result.returncode != 0:
            raise FapiError(args[0], result)
        return result


def _write_config(root: Path) -> Path:
    for name in ("user", "system", "log"):
        (root / name).mkdir(parents=True, exist_ok=True)
    path = root / "fapi-config.json"
    tcti = os.environ.get("TSS2_TCTI", "swtpm:host=127.0.0.1,port=2321")
    path.write_text(
        "{\n"
        '  "profile_name": "P_RSA2048SHA256",\n'
        '  "profile_dir": "/etc/tpm2-tss/fapi-profiles/",\n'
        f'  "user_dir": "{root / "user"}",\n'
        f'  "system_dir": "{root / "system"}",\n'
        f'  "tcti": "{tcti}",\n'
        '  "system_pcrs": [],\n'
        f'  "log_dir": "{root / "log"}",\n'
        '  "firmware_log_file": "/dev/null",\n'
        '  "ima_log_file": "/dev/null",\n'
        '  "ek_cert_less": "yes"\n'
        "}\n",
        encoding="utf-8",
    )
    return path


def _policy_json(digest: bytes) -> str:
    return (
        '{"description":"vault PCR 16","policy":[{"type":"POLICYPCR","pcrs":[{'
        '"pcr":16,"hashAlg":"TPM2_ALG_SHA256","digest":"'
        + digest.hex()
        + '"}]}]}'
    )


def _as_digest(data: bytes) -> bytes:
    if len(data) == 32:
        return data
    text = data.strip().decode("ascii", "replace")
    compact = "".join(text.split())
    if len(compact) == 64:
        try:
            return bytes.fromhex(compact)
        except ValueError:
            pass
    raise RuntimeError(f"unexpected PCR encoding, {len(data)} bytes")
