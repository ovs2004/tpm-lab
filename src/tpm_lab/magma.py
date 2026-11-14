"""Магма, ГОСТ Р 34.12-2015, блок 64 бита, ключ 256 бит.

Подстановки и расписание раундов взяты из стандарта. Контрольный
пример — опубликованный блок ГОСТ Р 34.12-2015
``4ee901e5c2d8ca3d``. Режимы — те же, что TPM считает для Кузнечика:
CTR, OFB, CBC, CFB, ECB. Гаммирование при s = n, как в ГОСТ Р 34.13-2015.
"""

from __future__ import annotations

# π0..π7 из таблицы ГОСТ Р 34.12-2015. Младшая тетрада идёт в π0.
_PI = (
    (12, 4, 6, 2, 10, 5, 11, 9, 14, 8, 13, 7, 0, 3, 15, 1),
    (6, 8, 2, 3, 9, 10, 5, 12, 1, 14, 4, 7, 11, 13, 0, 15),
    (11, 3, 5, 8, 2, 15, 10, 13, 14, 1, 7, 4, 12, 9, 6, 0),
    (12, 8, 2, 1, 13, 4, 15, 6, 7, 0, 10, 5, 3, 14, 9, 11),
    (7, 15, 5, 10, 8, 1, 6, 13, 0, 9, 3, 14, 11, 4, 2, 12),
    (5, 13, 15, 6, 9, 2, 12, 10, 11, 7, 8, 1, 4, 3, 14, 0),
    (8, 14, 2, 5, 6, 9, 1, 12, 15, 4, 11, 0, 13, 10, 3, 7),
    (1, 7, 14, 13, 0, 5, 8, 3, 4, 15, 10, 6, 9, 12, 11, 2),
)

# Локальный номер в libtpms 0.10.1. В заголовке этой версии дырка
# между NULL (0x0010) и SM3 (0x0012). В реестре TCG номера нет.
ALG = 0x0011
BLOCK = 8

# Контрольный пример ГОСТ Р 34.12-2015.
GOST_KEY = bytes.fromhex(
    "ffeeddccbbaa99887766554433221100f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff"
)
GOST_PLAIN = bytes.fromhex("fedcba9876543210")
GOST_CIPHER = bytes.fromhex("4ee901e5c2d8ca3d")

ALG_CTR = 0x0040
ALG_OFB = 0x0041
ALG_CBC = 0x0042
ALG_CFB = 0x0043
ALG_ECB = 0x0044


def _rot11(value: int) -> int:
    value &= 0xFFFFFFFF
    return ((value << 11) | (value >> 21)) & 0xFFFFFFFF


def _substitute(value: int) -> int:
    result = 0
    for index in range(8):
        nibble = (value >> (4 * index)) & 0xF
        result |= _PI[index][nibble] << (4 * index)
    return result


def _g(half: int, subkey: int) -> int:
    return _rot11(_substitute((half + subkey) & 0xFFFFFFFF))


def _round_keys(key: bytes) -> list[int]:
    if len(key) != 32:
        raise ValueError("Магма принимает ключ ровно 32 байта")
    # K1..K8 — 32-битные куски ключа слева направо. Первые 24 раунда
    # повторяют их трижды, последние восемь идут в обратном порядке.
    parts = [int.from_bytes(key[offset : offset + 4], "big") for offset in range(0, 32, 4)]
    return parts * 3 + list(reversed(parts))


def _split(block: bytes) -> tuple[int, int]:
    if len(block) != BLOCK:
        raise ValueError("блок Магмы — 8 байт")
    return int.from_bytes(block[:4], "big"), int.from_bytes(block[4:], "big")


def _join(left: int, right: int) -> bytes:
    return left.to_bytes(4, "big") + right.to_bytes(4, "big")


def encrypt_block(key: bytes, block: bytes) -> bytes:
    """32 раунда. Последний не меняет половины местами."""

    left, right = _split(block)
    keys = _round_keys(key)
    for index in range(31):
        left, right = right, left ^ _g(right, keys[index])
    left ^= _g(right, keys[31])
    return _join(left, right)


def decrypt_block(key: bytes, block: bytes) -> bytes:
    """Та же сеть, ключи в обратном порядке: G*[K1] после G[K32]...G[K2]."""

    left, right = _split(block)
    keys = list(reversed(_round_keys(key)))
    for index in range(31):
        left, right = right, left ^ _g(right, keys[index])
    left ^= _g(right, keys[31])
    return _join(left, right)


def gost_vector_matches() -> bool:
    return (
        encrypt_block(GOST_KEY, GOST_PLAIN) == GOST_CIPHER
        and decrypt_block(GOST_KEY, GOST_CIPHER) == GOST_PLAIN
    )


def _inc_block(block: bytes) -> bytes:
    value = (int.from_bytes(block, "big") + 1) % (1 << 64)
    return value.to_bytes(BLOCK, "big")


def crypt_mode(mode: int, key: bytes, iv: bytes, data: bytes, *, decrypt: bool = False) -> bytes:
    """Режимы TPM на блоке 8 байт. Счётчик и цепочка наружу не отдаются."""

    if mode in (ALG_ECB, ALG_CBC) and (len(data) % BLOCK) != 0:
        raise ValueError("ECB и CBC требуют целое число блоков")
    if mode != ALG_ECB and len(iv) != BLOCK:
        raise ValueError("IV Магмы — 8 байт")
    chain = bytearray(iv)
    out = bytearray()
    offset = 0
    while offset < len(data):
        take = min(BLOCK, len(data) - offset)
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
            if take < BLOCK:
                for index in range(take, BLOCK):
                    gamma[index] = 0
            chain = gamma
        elif mode == ALG_CBC:
            if decrypt:
                plain = bytearray(decrypt_block(key, block))
                for index in range(BLOCK):
                    plain[index] ^= chain[index]
                chain = bytearray(block)
                out.extend(plain)
            else:
                mixed = bytearray(block[index] ^ chain[index] for index in range(BLOCK))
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


def selftest_iv_ctr() -> bytes:
    """IV самопроверки libtpms для CTR: последний байт 0xff."""

    return bytes(0xFF - (BLOCK - index) for index in range(1, BLOCK + 1))


def selftest_iv_other() -> bytes:
    return bytes(range(BLOCK))


def selftest_outputs() -> dict[str, bytes]:
    """То, что CryptSymmetricEncrypt сравнит на старте swtpm."""

    data = GOST_PLAIN
    other = selftest_iv_other()
    return {
        "CTR": crypt_mode(ALG_CTR, GOST_KEY, selftest_iv_ctr(), data),
        "OFB": crypt_mode(ALG_OFB, GOST_KEY, other, data),
        "CBC": crypt_mode(ALG_CBC, GOST_KEY, other, data),
        "CFB": crypt_mode(ALG_CFB, GOST_KEY, other, data),
        "ECB": crypt_mode(ALG_ECB, GOST_KEY, b"", data),
    }


if __name__ == "__main__":
    if not gost_vector_matches():
        raise SystemExit(f"GOST mismatch {encrypt_block(GOST_KEY, GOST_PLAIN).hex()}")
    print("GOST R 34.12-2015 PASS", GOST_CIPHER.hex())
    sample = b"employee card........"  # 20 bytes, CTR/OFB/CFB; CBC uses a padded view below
    iv = bytes(range(8))
    for name, mode in (
        ("CTR", ALG_CTR),
        ("OFB", ALG_OFB),
        ("CFB", ALG_CFB),
    ):
        closed = crypt_mode(mode, GOST_KEY, iv, sample)
        opened = crypt_mode(mode, GOST_KEY, iv, closed, decrypt=True)
        if opened != sample:
            raise SystemExit(f"{name} roundtrip failed")
    aligned = sample[:16]
    for name, mode in (("CBC", ALG_CBC), ("ECB", ALG_ECB)):
        closed = crypt_mode(mode, GOST_KEY, iv, aligned)
        opened = crypt_mode(mode, GOST_KEY, iv, closed, decrypt=True)
        if opened != aligned:
            raise SystemExit(f"{name} roundtrip failed")
    for name, value in selftest_outputs().items():
        back = crypt_mode(
            {"CTR": ALG_CTR, "OFB": ALG_OFB, "CBC": ALG_CBC, "CFB": ALG_CFB, "ECB": ALG_ECB}[name],
            GOST_KEY,
            b"" if name == "ECB" else (selftest_iv_ctr() if name == "CTR" else selftest_iv_other()),
            value,
            decrypt=True,
        )
        if back != GOST_PLAIN:
            raise SystemExit(f"selftest {name} does not decrypt")
        print(name, value.hex())
