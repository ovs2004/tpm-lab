"""Команды TPM для Кузнечика, собранные байтами.

Номер 0x0024 локальный, системный tpm2-tss его не маршалит. Кадры
Create, Load, PolicyPCR и EncryptDecrypt2 уходят в swtpm напрямую.
Ключ сервиса создаёт TPM. Наружу возвращается завёрнутый объект, не
32 байта ключа.
"""

from __future__ import annotations

import hashlib
import os
import socket
import struct

from tpm_lab.kuznyechik import _inc_block

ALG = 0x0024
ECB = 0x0044
SYMCIPHER = 0x0025
SHA256 = 0x000B
RH_NULL = 0x40000007
ST_NO_SESSIONS = 0x8001
ST_SESSIONS = 0x8002
RS_PW = 0x40000009
CC_CREATE = 0x00000153
CC_LOAD = 0x00000157
CC_LOAD_EXTERNAL = 0x00000167
CC_FLUSH_CONTEXT = 0x00000165
CC_START_AUTH_SESSION = 0x00000176
CC_POLICY_PCR = 0x0000017F
CC_ENCRYPT_DECRYPT2 = 0x00000193
ALG_NULL = 0x0010
# fixedTPM | fixedParent | sensitiveDataOrigin | noDA | decrypt | sign
# userWithAuth сброшен: команду пускает только политика PCR.
ORIGIN_KEY = 0x00060432
CHUNK = 1024
# sign (bit 18) — шифрование, decrypt (bit 17) — расшифрование,
# userWithAuth (bit 6) — парольная сессия.
ENCRYPT_DECRYPT = 0x00060040


def u16(value: int) -> bytes:
    return struct.pack(">H", value)


def u32(value: int) -> bytes:
    return struct.pack(">I", value)


def tpm2b(payload: bytes) -> bytes:
    return u16(len(payload)) + payload


def command(code: int, body: bytes) -> bytes:
    payload = u16(ST_NO_SESSIONS) + u32(0) + u32(code) + body
    return payload[:2] + u32(len(payload)) + payload[6:]


def command_auth(code: int, handles: bytes, params: bytes, auth: bytes) -> bytes:
    payload = u16(ST_SESSIONS) + u32(0) + u32(code) + handles + u32(len(auth)) + auth + params
    return payload[:2] + u32(len(payload)) + payload[6:]


def password_session() -> bytes:
    return u32(RS_PW) + tpm2b(b"") + bytes([1]) + tpm2b(b"")


def transmit(blob: bytes) -> bytes:
    host = os.environ.get("TPM_LAB_SWTPM_HOST", "127.0.0.1")
    port = int(os.environ.get("TPM_LAB_SWTPM_PORT", "2321"))
    with socket.create_connection((host, port), timeout=5) as sock:
        sock.sendall(blob)
        header = sock.recv(10)
        if len(header) < 10:
            raise RuntimeError("short TPM header")
        total = struct.unpack(">I", header[2:6])[0]
        body = header
        while len(body) < total:
            chunk = sock.recv(total - len(body))
            if not chunk:
                break
            body += chunk
    return body


def response_code(response: bytes) -> int:
    return struct.unpack(">I", response[6:10])[0]


def load_external(key: bytes, alg: int = ALG) -> int:
    if len(key) != 32:
        raise ValueError("симметричный ключ — 32 байта")
    seed = bytes(32)
    unique = hashlib.sha256(seed + key).digest()
    sensitive = u16(SYMCIPHER) + tpm2b(b"") + tpm2b(seed) + tpm2b(key)
    parameters = u16(alg) + u16(256) + u16(ALG_NULL)
    public = (
        u16(SYMCIPHER)
        + u16(SHA256)
        + u32(ENCRYPT_DECRYPT)
        + tpm2b(b"")
        + parameters
        + tpm2b(unique)
    )
    response = transmit(command(CC_LOAD_EXTERNAL, tpm2b(sensitive) + tpm2b(public) + u32(RH_NULL)))
    code = response_code(response)
    if code != 0:
        raise RuntimeError(f"LoadExternal rc={code:#x} raw={response.hex()}")
    return struct.unpack(">I", response[10:14])[0]


def flush_context(handle: int) -> None:
    response = transmit(command(CC_FLUSH_CONTEXT, u32(handle)))
    code = response_code(response)
    if code != 0:
        raise RuntimeError(f"FlushContext rc={code:#x}")


def encrypt_block(handle: int, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("блок Кузнечика — 16 байт")
    params = tpm2b(block) + bytes([0]) + u16(ECB) + tpm2b(b"")
    blob = command_auth(CC_ENCRYPT_DECRYPT2, u32(handle), params, password_session())
    response = transmit(blob)
    code = response_code(response)
    if code != 0:
        raise RuntimeError(
            f"EncryptDecrypt2 handle={handle:#x} rc={code:#x} raw={response.hex()}"
        )
    out_size = struct.unpack(">H", response[14:16])[0]
    return response[16 : 16 + out_size]


def decrypt_block(handle: int, block: bytes) -> bytes:
    params = tpm2b(block) + bytes([1]) + u16(ECB) + tpm2b(b"")
    blob = command_auth(CC_ENCRYPT_DECRYPT2, u32(handle), params, password_session())
    response = transmit(blob)
    code = response_code(response)
    if code != 0:
        raise RuntimeError(
            f"EncryptDecrypt2 handle={handle:#x} rc={code:#x} raw={response.hex()}"
        )
    out_size = struct.unpack(">H", response[14:16])[0]
    return response[16 : 16 + out_size]


def take_tpm2b(buf: bytes, offset: int) -> tuple[bytes, int]:
    size = struct.unpack_from(">H", buf, offset)[0]
    end = offset + 2 + size
    if end > len(buf):
        raise RuntimeError("truncated TPM2B")
    return buf[offset:end], end


def parameter_area(response: bytes) -> bytes:
    code = response_code(response)
    if code != 0:
        raise RuntimeError(f"rc={code:#x} raw={response.hex()}")
    if response[0:2] == u16(ST_NO_SESSIONS):
        return response[10:]
    size = struct.unpack_from(">I", response, 10)[0]
    return response[14 : 14 + size]


def create_key(parent: int, policy: bytes, alg: int = ALG) -> tuple[bytes, bytes]:
    """TPM2_Create. sensitive.data пустой: ключ порождает TPM."""

    if len(policy) != 32:
        raise ValueError("политика PCR — 32 байта")
    sensitive = tpm2b(u16(0) + u16(0))
    public = tpm2b(
        u16(SYMCIPHER)
        + u16(SHA256)
        + u32(ORIGIN_KEY)
        + tpm2b(policy)
        + u16(alg)
        + u16(256)
        + u16(ALG_NULL)
        + tpm2b(b"")
    )
    body = sensitive + public + tpm2b(b"") + u32(0)
    response = transmit(command_auth(CC_CREATE, u32(parent), body, password_session()))
    params = parameter_area(response)
    private, offset = take_tpm2b(params, 0)
    public_out, _offset = take_tpm2b(params, offset)
    return private, public_out


def load_key(parent: int, private: bytes, public: bytes) -> int:
    response = transmit(command_auth(CC_LOAD, u32(parent), private + public, password_session()))
    if response_code(response) != 0:
        raise RuntimeError(f"Load rc={response_code(response):#x} raw={response.hex()}")
    # Ответный handle стоит до parameterSize: у Load есть R_HANDLE.
    return struct.unpack_from(">I", response, 10)[0]


def start_policy_session() -> int:
    nonce = os.urandom(16)
    body = (
        u32(RH_NULL)
        + u32(RH_NULL)
        + tpm2b(nonce)
        + tpm2b(b"")
        + bytes([1])
        + u16(ALG_NULL)
        + u16(SHA256)
    )
    response = transmit(command(CC_START_AUTH_SESSION, body))
    if response_code(response) != 0:
        raise RuntimeError(f"StartAuthSession rc={response_code(response):#x} raw={response.hex()}")
    return struct.unpack_from(">I", response, 10)[0]


def policy_pcr(session: int) -> None:
    # PCR 16: третий байт маски, бит 0.
    selection = u32(1) + u16(SHA256) + bytes([3, 0, 0, 1])
    response = transmit(command(CC_POLICY_PCR, u32(session) + tpm2b(b"") + selection))
    if response_code(response) != 0:
        raise RuntimeError(f"PolicyPCR rc={response_code(response):#x} raw={response.hex()}")


def policy_session_auth() -> bytes:
    session = start_policy_session()
    try:
        policy_pcr(session)
    except Exception:
        flush_context(session)
        raise
    nonce = os.urandom(16)
    # continueSession сброшен: после команды сессия заканчивается.
    return u32(session) + tpm2b(nonce) + bytes([0]) + tpm2b(b"")


def crypt_buffer(
    handle: int,
    mode: int,
    iv: bytes,
    data: bytes,
    decrypt: bool,
    auth,
    block: int = 16,
) -> bytes:
    """Один или несколько EncryptDecrypt2. auth() даёт сессию на каждый кусок."""

    if mode != ECB and len(iv) != block:
        raise ValueError(f"IV — {block} байт")
    if not data:
        return b""
    out = bytearray()
    cursor = iv
    offset = 0
    while offset < len(data):
        chunk = data[offset : offset + CHUNK]
        sent_iv = b"" if mode == ECB else cursor
        params = tpm2b(chunk) + bytes([1 if decrypt else 0]) + u16(mode) + tpm2b(sent_iv)
        auth_bytes = auth()
        session = struct.unpack_from(">I", auth_bytes, 0)[0]
        try:
            response = transmit(
                command_auth(CC_ENCRYPT_DECRYPT2, u32(handle), params, auth_bytes)
            )
            area = parameter_area(response)
        except Exception:
            if session != RS_PW:
                try:
                    flush_context(session)
                except Exception:
                    pass
            raise
        out_blob, next_offset = take_tpm2b(area, 0)
        iv_out, _next = take_tpm2b(area, next_offset)
        out.extend(out_blob[2:])
        if mode != ECB:
            cursor = iv_out[2:]
        offset += len(chunk)
    return bytes(out)


def crypt_ctr(key: bytes, iv: bytes, data: bytes) -> bytes:
    """Та же гамма, что в kuznyechik.crypt_ctr, но E(счётчик) считает TPM."""

    if len(iv) != 16:
        raise ValueError("счётчик Кузнечика — 16 байт")
    handle = load_external(key)
    try:
        out = bytearray()
        counter = iv
        offset = 0
        while offset < len(data):
            gamma = encrypt_block(handle, counter)
            chunk = data[offset : offset + 16]
            out.extend(byte ^ gamma[index] for index, byte in enumerate(chunk))
            offset += 16
            counter = _inc_block(counter)
        return bytes(out)
    finally:
        flush_context(handle)
