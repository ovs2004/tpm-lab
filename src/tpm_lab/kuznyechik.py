"""Кузнечик, ГОСТ Р 34.12-2015, блок 128 бит, и гаммирование поверх него.

Блочная функция совпадает с контрольным примером RFC 7801. Режим
гаммирования — ГОСТ Р 34.13-2015 при s = n: счётчик занимает весь
блок и растёт как целое big-endian. Это не команда TPM. В capabilities
текущего swtpm алгоритма нет, поэтому блок считает процесс рядом с TPM,
а ключ хранит сам TPM.
"""

from __future__ import annotations

# Подстановка π из ГОСТ Р 34.12-2015 / RFC 7801.
_PI = bytes([
    0xFC, 0xEE, 0xDD, 0x11, 0xCF, 0x6E, 0x31, 0x16,
    0xFB, 0xC4, 0xFA, 0xDA, 0x23, 0xC5, 0x04, 0x4D,
    0xE9, 0x77, 0xF0, 0xDB, 0x93, 0x2E, 0x99, 0xBA,
    0x17, 0x36, 0xF1, 0xBB, 0x14, 0xCD, 0x5F, 0xC1,
    0xF9, 0x18, 0x65, 0x5A, 0xE2, 0x5C, 0xEF, 0x21,
    0x81, 0x1C, 0x3C, 0x42, 0x8B, 0x01, 0x8E, 0x4F,
    0x05, 0x84, 0x02, 0xAE, 0xE3, 0x6A, 0x8F, 0xA0,
    0x06, 0x0B, 0xED, 0x98, 0x7F, 0xD4, 0xD3, 0x1F,
    0xEB, 0x34, 0x2C, 0x51, 0xEA, 0xC8, 0x48, 0xAB,
    0xF2, 0x2A, 0x68, 0xA2, 0xFD, 0x3A, 0xCE, 0xCC,
    0xB5, 0x70, 0x0E, 0x56, 0x08, 0x0C, 0x76, 0x12,
    0xBF, 0x72, 0x13, 0x47, 0x9C, 0xB7, 0x5D, 0x87,
    0x15, 0xA1, 0x96, 0x29, 0x10, 0x7B, 0x9A, 0xC7,
    0xF3, 0x91, 0x78, 0x6F, 0x9D, 0x9E, 0xB2, 0xB1,
    0x32, 0x75, 0x19, 0x3D, 0xFF, 0x35, 0x8A, 0x7E,
    0x6D, 0x54, 0xC6, 0x80, 0xC3, 0xBD, 0x0D, 0x57,
    0xDF, 0xF5, 0x24, 0xA9, 0x3E, 0xA8, 0x43, 0xC9,
    0xD7, 0x79, 0xD6, 0xF6, 0x7C, 0x22, 0xB9, 0x03,
    0xE0, 0x0F, 0xEC, 0xDE, 0x7A, 0x94, 0xB0, 0xBC,
    0xDC, 0xE8, 0x28, 0x50, 0x4E, 0x33, 0x0A, 0x4A,
    0xA7, 0x97, 0x60, 0x73, 0x1E, 0x00, 0x62, 0x44,
    0x1A, 0xB8, 0x38, 0x82, 0x64, 0x9F, 0x26, 0x41,
    0xAD, 0x45, 0x46, 0x92, 0x27, 0x5E, 0x55, 0x2F,
    0x8C, 0xA3, 0xA5, 0x7D, 0x69, 0xD5, 0x95, 0x3B,
    0x07, 0x58, 0xB3, 0x40, 0x86, 0xAC, 0x1D, 0xF7,
    0x30, 0x37, 0x6B, 0xE4, 0x88, 0xD9, 0xE7, 0x89,
    0xE1, 0x1B, 0x83, 0x49, 0x4C, 0x3F, 0xF8, 0xFE,
    0x8D, 0x53, 0xAA, 0x90, 0xCA, 0xD8, 0x85, 0x61,
    0x20, 0x71, 0x67, 0xA4, 0x2D, 0x2B, 0x09, 0x5B,
    0xCB, 0x9B, 0x25, 0xD0, 0xBE, 0xE5, 0x6C, 0x52,
    0x59, 0xA6, 0x74, 0xD2, 0xE6, 0xF4, 0xB4, 0xC0,
    0xD1, 0x66, 0xAF, 0xC2, 0x39, 0x4B, 0x63, 0xB6,
])

_LVEC = bytes([
    0x94, 0x20, 0x85, 0x10, 0xC2, 0xC0, 0x01, 0xFB,
    0x01, 0xC0, 0xC2, 0x10, 0x85, 0x20, 0x94, 0x01,
])

# RFC 7801, раздел с контрольным примером.
RFC_KEY = bytes.fromhex(
    "8899AABBCCDDEEFF0011223344556677FEDCBA98765432100123456789ABCDEF"
)
RFC_PLAIN = bytes.fromhex("1122334455667700FFEEDDCCBBAA9988")
RFC_CIPHER = bytes.fromhex("7F679D90BEBC24305A468D42B9D4EDCD")

_PI_INV = bytearray(256)
for _index, _value in enumerate(_PI):
    _PI_INV[_value] = _index
_PI_INV = bytes(_PI_INV)


def _mul(left: int, right: int) -> int:
    """Умножение в GF(2^8) с полиномом x^8 + x^7 + x^6 + x + 1."""

    result = 0
    while right:
        if right & 1:
            result ^= left
        left = ((left << 1) & 0xFF) ^ (0xC3 if left & 0x80 else 0)
        right >>= 1
    return result


def _xor(left: bytes, right: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(left, right, strict=True))


def _s(block: bytes) -> bytes:
    return bytes(_PI[byte] for byte in block)


def _s_inv(block: bytes) -> bytes:
    return bytes(_PI_INV[byte] for byte in block)


def _l(block: bytes) -> bytes:
    state = bytearray(block)
    for _ in range(16):
        value = state[15]
        for index in range(14, -1, -1):
            state[index + 1] = state[index]
            value ^= _mul(state[index], _LVEC[index])
        state[0] = value
    return bytes(state)


def _l_inv(block: bytes) -> bytes:
    state = bytearray(block)
    for _ in range(16):
        value = state[0]
        for index in range(15):
            state[index] = state[index + 1]
            value ^= _mul(state[index], _LVEC[index])
        state[15] = value
    return bytes(state)


def _round_keys(key: bytes) -> list[bytes]:
    if len(key) != 32:
        raise ValueError("Кузнечик принимает ключ ровно 32 байта")
    left = key[:16]
    right = key[16:]
    keys = [left, right]
    for index in range(1, 33):
        constant = bytearray(16)
        constant[15] = index
        mixed = _l(bytes(constant))
        updated = _l(_s(_xor(left, mixed)))
        updated = _xor(updated, right)
        right = left
        left = updated
        if index % 8 == 0:
            keys.append(left)
            keys.append(right)
    return keys


def encrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("блок Кузнечика — 16 байт")
    keys = _round_keys(key)
    state = block
    for round_key in keys[:9]:
        state = _l(_s(_xor(state, round_key)))
    return _xor(state, keys[9])


def decrypt_block(key: bytes, block: bytes) -> bytes:
    if len(block) != 16:
        raise ValueError("блок Кузнечика — 16 байт")
    keys = _round_keys(key)
    state = _xor(block, keys[9])
    for round_key in reversed(keys[:9]):
        state = _xor(_s_inv(_l_inv(state)), round_key)
    return state


def rfc_vector_matches() -> bool:
    return (
        encrypt_block(RFC_KEY, RFC_PLAIN) == RFC_CIPHER
        and decrypt_block(RFC_KEY, RFC_CIPHER) == RFC_PLAIN
    )


def _inc_block(block: bytes) -> bytes:
    value = (int.from_bytes(block, "big") + 1) % (1 << 128)
    return value.to_bytes(16, "big")


ALG_CTR = 0x0040
ALG_OFB = 0x0041
ALG_CBC = 0x0042
ALG_CFB = 0x0043
ALG_ECB = 0x0044


def crypt_mode(mode: int, key: bytes, iv: bytes, data: bytes, *, decrypt: bool = False) -> bytes:
    """Те же режимы, что TPM считает для симметричного ключа.

    Возвращает только результат. Счётчик и цепочка здесь не наружу:
    сверка с TPM идёт по шифртексту одного вызова.
    """

    if mode in (ALG_ECB, ALG_CBC) and (len(data) % 16) != 0:
        raise ValueError("ECB и CBC требуют целое число блоков")
    if mode != ALG_ECB and len(iv) != 16:
        raise ValueError("IV — 16 байт")
    chain = bytearray(iv)
    out = bytearray()
    offset = 0
    while offset < len(data):
        take = min(16, len(data) - offset)
        block = data[offset : offset + take]
        if mode == ALG_CTR:
            gamma = encrypt_block(key, bytes(chain))
            out.extend(byte ^ gamma[index] for index, byte in enumerate(block))
            chain = bytearray(_inc_block(bytes(chain)))
        elif mode == ALG_OFB:
            gamma = encrypt_block(key, bytes(chain))
            chain = bytearray(gamma)
            out.extend(byte ^ gamma[index] for index, byte in enumerate(block))
        elif mode == ALG_CFB:
            gamma = bytearray(encrypt_block(key, bytes(chain)))
            mixed = bytearray(block[index] ^ gamma[index] for index in range(take))
            out.extend(mixed)
            if decrypt:
                gamma[:take] = block
            else:
                gamma[:take] = mixed
            if take < 16:
                for index in range(take, 16):
                    gamma[index] = 0
            chain = gamma
        elif mode == ALG_CBC:
            if decrypt:
                plain = bytearray(decrypt_block(key, block))
                for index in range(16):
                    plain[index] ^= chain[index]
                chain = bytearray(block)
                out.extend(plain)
            else:
                mixed = bytearray(block[index] ^ chain[index] for index in range(16))
                chain = bytearray(encrypt_block(key, bytes(mixed)))
                out.extend(chain)
        elif mode == ALG_ECB:
            if decrypt:
                out.extend(decrypt_block(key, block))
            else:
                out.extend(encrypt_block(key, block))
        else:
            raise ValueError("неизвестный режим")
        offset += take
    return bytes(out)


def crypt_ctr(key: bytes, iv: bytes, data: bytes) -> bytes:
    """Гаммирование. Та же функция и шифрует, и расшифровывает."""

    if len(iv) != 16:
        raise ValueError("счётчик Кузнечика — 16 байт")
    out = bytearray()
    counter = iv
    offset = 0
    while offset < len(data):
        gamma = encrypt_block(key, counter)
        chunk = data[offset : offset + 16]
        out.extend(byte ^ gamma[index] for index, byte in enumerate(chunk))
        offset += 16
        counter = _inc_block(counter)
    return bytes(out)


# Общий пример для сверки с native/kuznyechik.c. Не вектор из стандарта:
# блок закрывает RFC 7801, а эта строка ловит расхождение двух реализаций режима.
CTR_SAMPLE_IV = bytes(range(16))
CTR_SAMPLE_PLAIN = b"config-bound record"
CTR_SAMPLE_CIPHER = bytes.fromhex("c4c2c6bebc02b9e43c2fadab0df61373c92069")


if __name__ == "__main__":
    if not rfc_vector_matches():
        raise SystemExit("RFC 7801 mismatch")
    print(CTR_SAMPLE_CIPHER.hex())
