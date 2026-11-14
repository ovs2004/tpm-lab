#!/usr/bin/env python3
"""Подставляет Магму в дерево libtpms 0.10.x рядом с Кузнечиком.

Скрипт запускается после apply_kuznyechik.py. Номер 0x0011 в заголовке
этой версии свободен (между NULL 0x0010 и SM3 0x0012) и не равен 0x0024.
В реестре TCG за ним ничего не закреплено.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALG = "0x0011"


def replace(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text(encoding="utf-8")
    found = text.count(old)
    if found < count:
        raise SystemExit(f"anchor missing in {path}: {old[:80]!r} ({found}<{count})")
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def patch(tree: Path) -> None:
    profile = tree / "src/tpm2/TpmProfile_Common.h"
    replace(
        profile,
        "#define     KUZNYECHIK_256              (YES * ALG_KUZNYECHIK)\n",
        "#define     KUZNYECHIK_256              (YES * ALG_KUZNYECHIK)\n"
        "#define ALG_MAGMA                   ALG_YES\n"
        "#define     MAGMA_256                   (YES * ALG_MAGMA)\n",
    )
    replace(
        profile,
        "#define ALG_SYMCIPHER               (ALG_AES || ALG_SM4 || ALG_CAMELLIA || ALG_KUZNYECHIK)\n",
        "#define ALG_SYMCIPHER               (ALG_AES || ALG_SM4 || ALG_CAMELLIA || ALG_KUZNYECHIK || ALG_MAGMA)\n",
    )

    defines = tree / "src/tpm2/TpmAlgorithmDefines.h"
    replace(
        defines,
        "#define MAX_KUZNYECHIK_BLOCK_SIZE_BYTES    KUZNYECHIK_MAX_BLOCK_SIZE\n",
        "#define MAX_KUZNYECHIK_BLOCK_SIZE_BYTES    KUZNYECHIK_MAX_BLOCK_SIZE\n"
        "// Experimental Magma. Not a TCG registry assignment.\n"
        "#define MAGMA_KEY_SIZES_BITS                (256 * MAGMA_256)\n"
        "#if MAGMA_256\n"
        "#   define MAGMA_MAX_KEY_SIZE_BITS         256\n"
        "#else\n"
        "#   define MAGMA_MAX_KEY_SIZE_BITS         0\n"
        "#endif\n"
        "#define MAX_MAGMA_KEY_BITS                 MAGMA_MAX_KEY_SIZE_BITS\n"
        "#define MAX_MAGMA_KEY_BYTES                ((MAGMA_MAX_KEY_SIZE_BITS + 7) / 8)\n"
        "#define MAGMA_256_BLOCK_SIZE_BYTES         (MAGMA_256 * 8)\n"
        "#define MAGMA_BLOCK_SIZES                  MAGMA_256_BLOCK_SIZE_BYTES\n"
        "#if ALG_MAGMA\n"
        "#   define MAGMA_MAX_BLOCK_SIZE            8\n"
        "#else\n"
        "#   define MAGMA_MAX_BLOCK_SIZE            0\n"
        "#endif\n"
        "#define MAX_MAGMA_BLOCK_SIZE_BYTES         MAGMA_MAX_BLOCK_SIZE\n",
    )
    replace(
        defines,
        "(MAX(AES_MAX_KEY_SIZE_BITS,      MAX(CAMELLIA_MAX_KEY_SIZE_BITS,\t\\\n"
        "\t\t\t\t\t MAX(KUZNYECHIK_MAX_KEY_SIZE_BITS, MAX(SM4_MAX_KEY_SIZE_BITS, MAX(TDES_MAX_KEY_SIZE_BITS, \\\n"
        "\t\t\t\t\t\t\t\t\t     0))))))\n",
        "(MAX(AES_MAX_KEY_SIZE_BITS,      MAX(CAMELLIA_MAX_KEY_SIZE_BITS,\t\\\n"
        "\t\t\t\t\t MAX(KUZNYECHIK_MAX_KEY_SIZE_BITS, MAX(MAGMA_MAX_KEY_SIZE_BITS, MAX(SM4_MAX_KEY_SIZE_BITS, MAX(TDES_MAX_KEY_SIZE_BITS, \\\n"
        "\t\t\t\t\t\t\t\t\t     0)))))))\n",
    )

    types = tree / "src/tpm2/TpmTypes.h"
    replace(
        types,
        "#define     ALG_SM3_256_VALUE           0x0012\n",
        "#define     ALG_MAGMA_VALUE             " + ALG + "\n"
        "#define TPM_ALG_MAGMA                   (TPM_ALG_ID)(ALG_MAGMA_VALUE)\n"
        "#define     ALG_SM3_256_VALUE           0x0012\n",
    )
    replace(
        types,
        "typedef  TPM_KEY_BITS       TPMI_KUZNYECHIK_KEY_BITS;\n",
        "typedef  TPM_KEY_BITS       TPMI_KUZNYECHIK_KEY_BITS;\n"
        "typedef  TPM_KEY_BITS       TPMI_MAGMA_KEY_BITS;\n",
    )
    replace(
        types,
        "#if \tALG_KUZNYECHIK\n    TPMI_KUZNYECHIK_KEY_BITS kuznyechik;\n#endif\n",
        "#if \tALG_KUZNYECHIK\n    TPMI_KUZNYECHIK_KEY_BITS kuznyechik;\n#endif\n"
        "#if \tALG_MAGMA\n    TPMI_MAGMA_KEY_BITS      magma;\n#endif\n",
    )
    replace(
        types,
        "#if \tALG_KUZNYECHIK\n    TPMI_ALG_SYM_MODE       kuznyechik;\n#endif\n",
        "#if \tALG_KUZNYECHIK\n    TPMI_ALG_SYM_MODE       kuznyechik;\n#endif\n"
        "#if \tALG_MAGMA\n    TPMI_ALG_SYM_MODE       magma;\n#endif\n",
    )

    crypt = tree / "src/tpm2/crypto/CryptSym.h"
    replace(
        crypt,
        "#if ALG_KUZNYECHIK\n#  define IF_IMPLEMENTED_KUZNYECHIK(op) op(KUZNYECHIK, kuznyechik)\n#else\n#  define IF_IMPLEMENTED_KUZNYECHIK(op)\n#endif\n",
        "#if ALG_KUZNYECHIK\n#  define IF_IMPLEMENTED_KUZNYECHIK(op) op(KUZNYECHIK, kuznyechik)\n#else\n#  define IF_IMPLEMENTED_KUZNYECHIK(op)\n#endif\n"
        "#if ALG_MAGMA\n#  define IF_IMPLEMENTED_MAGMA(op) op(MAGMA, magma)\n#else\n#  define IF_IMPLEMENTED_MAGMA(op)\n#endif\n",
    )
    replace(
        crypt,
        "    IF_IMPLEMENTED_KUZNYECHIK(op) \\\n    IF_IMPLEMENTED_TDES(op)\n",
        "    IF_IMPLEMENTED_KUZNYECHIK(op) \\\n    IF_IMPLEMENTED_MAGMA(op) \\\n    IF_IMPLEMENTED_TDES(op)\n",
    )
    replace(
        crypt,
        "    IF_IMPLEMENTED_KUZNYECHIK(op)\t\t\t/* libtpms added end */\n",
        "    IF_IMPLEMENTED_KUZNYECHIK(op) \\\n    IF_IMPLEMENTED_MAGMA(op)\t\t\t/* libtpms added end */\n",
    )

    ossl = tree / "src/tpm2/crypto/openssl/TpmToOsslSym.h"
    replace(
        ossl,
        "int Kuznyechik_crypt(int decrypt, unsigned mode, const unsigned char *key, unsigned char *iv,\n"
        "                     const unsigned char *in, unsigned char *out, int size);\n",
        "int Kuznyechik_crypt(int decrypt, unsigned mode, const unsigned char *key, unsigned char *iv,\n"
        "                     const unsigned char *in, unsigned char *out, int size);\n\n"
        "typedef struct { unsigned char key[32]; } tpmKeyScheduleMAGMA;\n"
        "#define TpmCryptSetEncryptKeyMAGMA(key, keySizeInBits, schedule) \\\n"
        "    Magma_set_key((key), (keySizeInBits), (unsigned char *)(schedule))\n"
        "#define TpmCryptSetDecryptKeyMAGMA(key, keySizeInBits, schedule) \\\n"
        "    Magma_set_key((key), (keySizeInBits), (unsigned char *)(schedule))\n"
        "#define TpmCryptEncryptMAGMA Magma_encrypt\n"
        "#define TpmCryptDecryptMAGMA Magma_decrypt\n"
        "#define TpmCryptFinalMAGMA NULL\n"
        "int Magma_set_key(const unsigned char *key, int bits, unsigned char *schedule);\n"
        "void Magma_encrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);\n"
        "void Magma_decrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);\n"
        "int Magma_crypt(int decrypt, unsigned mode, const unsigned char *key, unsigned char *iv,\n"
        "                const unsigned char *in, unsigned char *out, int size);\n",
    )

    sym = tree / "src/tpm2/crypto/openssl/CryptSym.c"
    def magma_hook(decrypt: int) -> str:
        return (
            "    if (algorithm == TPM_ALG_MAGMA) {\n"
            "        int rc;\n"
            "        if (keySizeInBits != 256 || blockSize != 8)\n"
            "            return TPM_RC_VALUE;\n"
            f"        rc = Magma_crypt({decrypt}, mode, key, iv, dIn, dOut, dSize);\n"
            "        if (rc == 1)\n"
            "            return TPM_RC_SIZE;\n"
            "        if (rc != 0)\n"
            "            return TPM_RC_MODE;\n"
            "        return TPM_RC_SUCCESS;\n"
            "    }\n"
        )

    kuz_enc = (
        "    if (algorithm == TPM_ALG_KUZNYECHIK) {\n"
        "        int rc;\n"
        "        if (keySizeInBits != 256 || blockSize != 16)\n"
        "            return TPM_RC_VALUE;\n"
        "        rc = Kuznyechik_crypt(0, mode, key, iv, dIn, dOut, dSize);\n"
    )
    kuz_dec = kuz_enc.replace("Kuznyechik_crypt(0,", "Kuznyechik_crypt(1,")
    replace(sym, kuz_enc, magma_hook(0) + kuz_enc)
    replace(sym, kuz_dec, magma_hook(1) + kuz_dec)

    runtime = tree / "src/tpm2/RuntimeAlgorithm.c"
    replace(
        runtime,
        "static const struct KeySizes s_KeySizesKuznyechik[] = {\n"
        "    { .enabled = KUZNYECHIK_256, .size = 256, .stateFormatLevel = 1 },\n"
        "    { .enabled = false         , .size = 0  , .stateFormatLevel = 0 },\n"
        "};\n",
        "static const struct KeySizes s_KeySizesKuznyechik[] = {\n"
        "    { .enabled = KUZNYECHIK_256, .size = 256, .stateFormatLevel = 1 },\n"
        "    { .enabled = false         , .size = 0  , .stateFormatLevel = 0 },\n"
        "};\n"
        "static const struct KeySizes s_KeySizesMagma[] = {\n"
        "    { .enabled = MAGMA_256, .size = 256, .stateFormatLevel = 1 },\n"
        "    { .enabled = false    , .size = 0  , .stateFormatLevel = 0 },\n"
        "};\n",
    )
    replace(
        runtime,
        '    [TPM_ALG_KUZNYECHIK] = SYMMETRIC(ALG_KUZNYECHIK, "kuznyechik", s_KeySizesKuznyechik, true, 1),\n',
        '    [TPM_ALG_KUZNYECHIK] = SYMMETRIC(ALG_KUZNYECHIK, "kuznyechik", s_KeySizesKuznyechik, true, 1),\n'
        '    [TPM_ALG_MAGMA] = SYMMETRIC(ALG_MAGMA, "magma", s_KeySizesMagma, true, 1),\n',
    )

    cap = tree / "src/tpm2/AlgorithmCap.c"
    replace(
        cap,
        "#if ALG_KUZNYECHIK\n\t{TPM_ALG_KUZNYECHIK,     TPMA_ALGORITHM_INITIALIZER(0, 1, 0, 0, 0, 0, 0, 0, 0)},\n#endif\n",
        "#if ALG_KUZNYECHIK\n\t{TPM_ALG_KUZNYECHIK,     TPMA_ALGORITHM_INITIALIZER(0, 1, 0, 0, 0, 0, 0, 0, 0)},\n#endif\n"
        "#if ALG_MAGMA\n\t{TPM_ALG_MAGMA,          TPMA_ALGORITHM_INITIALIZER(0, 1, 0, 0, 0, 0, 0, 0, 0)},\n#endif\n",
    )

    tests = tree / "src/tpm2/AlgorithmTests.c"
    replace(
        tests,
        "    if(alg == TPM_ALG_AES || alg == TPM_ALG_SM4 || alg == TPM_ALG_CAMELLIA || alg == TPM_ALG_TDES || alg == TPM_ALG_KUZNYECHIK)\n",
        "    if(alg == TPM_ALG_AES || alg == TPM_ALG_SM4 || alg == TPM_ALG_CAMELLIA || alg == TPM_ALG_TDES || alg == TPM_ALG_KUZNYECHIK || alg == TPM_ALG_MAGMA)\n",
    )
    replace(
        tests,
        "#  if ALG_KUZNYECHIK\n\t\t  case TPM_ALG_KUZNYECHIK:\n#  endif\n",
        "#  if ALG_KUZNYECHIK\n\t\t  case TPM_ALG_KUZNYECHIK:\n#  endif\n"
        "#  if ALG_MAGMA\n\t\t  case TPM_ALG_MAGMA:\n#  endif\n",
    )

    selftest = tree / "src/tpm2/SelfTest.h"
    replace(
        selftest,
        "#define KUZNYECHIK_ENTRIES (KUZNYECHIK_256)\n"
        "#define NUM_SYMS (AES_ENTRIES + SM4_ENTRIES + CAMELLIA_ENTRIES + TDES_ENTRIES + KUZNYECHIK_ENTRIES)\n",
        "#define KUZNYECHIK_ENTRIES (KUZNYECHIK_256)\n"
        "#define MAGMA_ENTRIES (MAGMA_256)\n"
        "#define NUM_SYMS (AES_ENTRIES + SM4_ENTRIES + CAMELLIA_ENTRIES + TDES_ENTRIES + KUZNYECHIK_ENTRIES + MAGMA_ENTRIES)\n",
    )

    vectors = tree / "src/tpm2/SymmetricTest.h"
    replace(
        vectors,
        "static const BYTE dataOut_KUZNYECHIK_ECB[16] = {\n"
        "    0x7F,0x67,0x9D,0x90,0xBE,0xBC,0x24,0x30,0x5A,0x46,0x8D,0x42,0xB9,0xD4,0xED,0xCD};\n"
        "#endif\n",
        "static const BYTE dataOut_KUZNYECHIK_ECB[16] = {\n"
        "    0x7F,0x67,0x9D,0x90,0xBE,0xBC,0x24,0x30,0x5A,0x46,0x8D,0x42,0xB9,0xD4,0xED,0xCD};\n"
        "#endif\n"
        "#if ALG_MAGMA\n"
        "static const BYTE key_MAGMA[32] = {\n"
        "    0xff,0xee,0xdd,0xcc,0xbb,0xaa,0x99,0x88,0x77,0x66,0x55,0x44,0x33,0x22,0x11,0x00,\n"
        "    0xf0,0xf1,0xf2,0xf3,0xf4,0xf5,0xf6,0xf7,0xf8,0xf9,0xfa,0xfb,0xfc,0xfd,0xfe,0xff};\n"
        "static const BYTE dataIn_MAGMA[8] = {0xfe,0xdc,0xba,0x98,0x76,0x54,0x32,0x10};\n"
        "static const BYTE dataOut_MAGMA_CTR[8] = {0x93,0xab,0xb9,0xc2,0x36,0x92,0x92,0x31};\n"
        "static const BYTE dataOut_MAGMA_OFB[8] = {0xa6,0xba,0xeb,0xbd,0xfc,0xe9,0x36,0x54};\n"
        "static const BYTE dataOut_MAGMA_CBC[8] = {0x97,0x73,0x24,0xb1,0xad,0xa2,0xb5,0x84};\n"
        "static const BYTE dataOut_MAGMA_CFB[8] = {0xa6,0xba,0xeb,0xbd,0xfc,0xe9,0x36,0x54};\n"
        "static const BYTE dataOut_MAGMA_ECB[8] = {0x4e,0xe9,0x01,0xe5,0xc2,0xd8,0xca,0x3d};\n"
        "#endif\n",
    )
    replace(
        vectors,
        "#if ALG_KUZNYECHIK\n"
        "    {TPM_ALG_KUZNYECHIK, 256, key_KUZNYECHIK, 16, sizeof(dataIn_KUZNYECHIK), dataIn_KUZNYECHIK,\n"
        "     {dataOut_KUZNYECHIK_CTR, dataOut_KUZNYECHIK_OFB, dataOut_KUZNYECHIK_CBC,\n"
        "      dataOut_KUZNYECHIK_CFB, dataOut_KUZNYECHIK_ECB}},\n"
        "#endif\n",
        "#if ALG_KUZNYECHIK\n"
        "    {TPM_ALG_KUZNYECHIK, 256, key_KUZNYECHIK, 16, sizeof(dataIn_KUZNYECHIK), dataIn_KUZNYECHIK,\n"
        "     {dataOut_KUZNYECHIK_CTR, dataOut_KUZNYECHIK_OFB, dataOut_KUZNYECHIK_CBC,\n"
        "      dataOut_KUZNYECHIK_CFB, dataOut_KUZNYECHIK_ECB}},\n"
        "#endif\n"
        "#if ALG_MAGMA\n"
        "    {TPM_ALG_MAGMA, 256, key_MAGMA, 8, sizeof(dataIn_MAGMA), dataIn_MAGMA,\n"
        "     {dataOut_MAGMA_CTR, dataOut_MAGMA_OFB, dataOut_MAGMA_CBC,\n"
        "      dataOut_MAGMA_CFB, dataOut_MAGMA_ECB}},\n"
        "#endif\n",
    )

    unmarshal = tree / "src/tpm2/Unmarshal.c"
    needle = "#if ALG_KUZNYECHIK\n\t  case TPM_ALG_KUZNYECHIK:\n#endif\n"
    text = unmarshal.read_text(encoding="utf-8")
    found = text.count(needle)
    if found < 2:
        raise SystemExit(f"sym unmarshal anchors missing: {found}")
    insert = needle + "#if ALG_MAGMA\n\t  case TPM_ALG_MAGMA:\n#endif\n"
    unmarshal.write_text(text.replace(needle, insert), encoding="utf-8")
    replace(
        unmarshal,
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\trc = TPMI_KUZNYECHIK_KEY_BITS_Unmarshal(&target->kuznyechik, buffer, size);\n\tbreak;\n#endif\n",
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\trc = TPMI_KUZNYECHIK_KEY_BITS_Unmarshal(&target->kuznyechik, buffer, size);\n\tbreak;\n#endif\n"
        "#if ALG_MAGMA\n      case TPM_ALG_MAGMA:\n\trc = TPMI_MAGMA_KEY_BITS_Unmarshal(&target->magma, buffer, size);\n\tbreak;\n#endif\n",
    )
    replace(
        unmarshal,
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\trc = TPMI_ALG_SYM_MODE_Unmarshal(&target->kuznyechik, buffer, size, YES);\n\tbreak;\n#endif\n",
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\trc = TPMI_ALG_SYM_MODE_Unmarshal(&target->kuznyechik, buffer, size, YES);\n\tbreak;\n#endif\n"
        "#if ALG_MAGMA\n      case TPM_ALG_MAGMA:\n\trc = TPMI_ALG_SYM_MODE_Unmarshal(&target->magma, buffer, size, YES);\n\tbreak;\n#endif\n",
    )
    replace(
        unmarshal,
        "    if (rc == TPM_RC_SUCCESS && *target != 256)\n\trc = TPM_RC_VALUE;\n    return rc;\n}\n#endif\n\n#if ALG_SM4\nTPM_RC\nTPMI_SM4_KEY_BITS_Unmarshal",
        "    if (rc == TPM_RC_SUCCESS && *target != 256)\n\trc = TPM_RC_VALUE;\n    return rc;\n}\n#endif\n\n"
        "#if ALG_MAGMA\nTPM_RC\nTPMI_MAGMA_KEY_BITS_Unmarshal(TPMI_MAGMA_KEY_BITS *target, BYTE **buffer, INT32 *size)\n{\n"
        "    TPM_RC rc = TPM_RC_SUCCESS;\n"
        "    if (rc == TPM_RC_SUCCESS)\n\trc = TPM_KEY_BITS_Unmarshal(target, buffer, size);\n"
        "    if (rc == TPM_RC_SUCCESS && *target != 256)\n\trc = TPM_RC_VALUE;\n"
        "    return rc;\n}\n#endif\n\n#if ALG_SM4\nTPM_RC\nTPMI_SM4_KEY_BITS_Unmarshal",
    )

    decl = tree / "src/tpm2/Unmarshal_fp.h"
    replace(
        decl,
        "#if ALG_KUZNYECHIK\n    TPM_RC\n    TPMI_KUZNYECHIK_KEY_BITS_Unmarshal(TPMI_KUZNYECHIK_KEY_BITS *target, BYTE **buffer, INT32 *size);\n#endif\n",
        "#if ALG_KUZNYECHIK\n    TPM_RC\n    TPMI_KUZNYECHIK_KEY_BITS_Unmarshal(TPMI_KUZNYECHIK_KEY_BITS *target, BYTE **buffer, INT32 *size);\n#endif\n"
        "#if ALG_MAGMA\n    TPM_RC\n    TPMI_MAGMA_KEY_BITS_Unmarshal(TPMI_MAGMA_KEY_BITS *target, BYTE **buffer, INT32 *size);\n#endif\n",
    )

    marshal = tree / "src/tpm2/Marshal.c"
    replace(
        marshal,
        "#if ALG_KUZNYECHIK\nUINT16\nTPMI_KUZNYECHIK_KEY_BITS_Marshal(TPMI_KUZNYECHIK_KEY_BITS *source, BYTE **buffer, INT32 *size)\n{\n"
        "    return TPM_KEY_BITS_Marshal(source, buffer, size);\n}\n#endif\n\n",
        "#if ALG_KUZNYECHIK\nUINT16\nTPMI_KUZNYECHIK_KEY_BITS_Marshal(TPMI_KUZNYECHIK_KEY_BITS *source, BYTE **buffer, INT32 *size)\n{\n"
        "    return TPM_KEY_BITS_Marshal(source, buffer, size);\n}\n#endif\n\n"
        "#if ALG_MAGMA\nUINT16\nTPMI_MAGMA_KEY_BITS_Marshal(TPMI_MAGMA_KEY_BITS *source, BYTE **buffer, INT32 *size)\n{\n"
        "    return TPM_KEY_BITS_Marshal(source, buffer, size);\n}\n#endif\n\n",
    )
    replace(
        marshal,
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\twritten += TPMI_KUZNYECHIK_KEY_BITS_Marshal(&source->kuznyechik, buffer, size);\n\tbreak;\n#endif\n",
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\twritten += TPMI_KUZNYECHIK_KEY_BITS_Marshal(&source->kuznyechik, buffer, size);\n\tbreak;\n#endif\n"
        "#if ALG_MAGMA\n      case TPM_ALG_MAGMA:\n\twritten += TPMI_MAGMA_KEY_BITS_Marshal(&source->magma, buffer, size);\n\tbreak;\n#endif\n",
    )
    replace(
        marshal,
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\twritten += TPMI_ALG_SYM_MODE_Marshal(&source->kuznyechik, buffer, size);\n\tbreak;\n#endif\n",
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\twritten += TPMI_ALG_SYM_MODE_Marshal(&source->kuznyechik, buffer, size);\n\tbreak;\n#endif\n"
        "#if ALG_MAGMA\n      case TPM_ALG_MAGMA:\n\twritten += TPMI_ALG_SYM_MODE_Marshal(&source->magma, buffer, size);\n\tbreak;\n#endif\n",
    )

    marshal_fp = tree / "src/tpm2/Marshal_fp.h"
    replace(
        marshal_fp,
        "#if ALG_KUZNYECHIK\n    UINT16\n    TPMI_KUZNYECHIK_KEY_BITS_Marshal(TPMI_KUZNYECHIK_KEY_BITS *source, BYTE **buffer, INT32 *size);\n#endif\n",
        "#if ALG_KUZNYECHIK\n    UINT16\n    TPMI_KUZNYECHIK_KEY_BITS_Marshal(TPMI_KUZNYECHIK_KEY_BITS *source, BYTE **buffer, INT32 *size);\n#endif\n"
        "#if ALG_MAGMA\n    UINT16\n    TPMI_MAGMA_KEY_BITS_Marshal(TPMI_MAGMA_KEY_BITS *source, BYTE **buffer, INT32 *size);\n#endif\n",
    )

    makefile = tree / "src/Makefile.am"
    replace(
        makefile,
        "\ttpm2/crypto/openssl/kuznyechik.c \\\n",
        "\ttpm2/crypto/openssl/kuznyechik.c \\\n\ttpm2/crypto/openssl/magma.c \\\n",
    )
    shutil.copyfile(ROOT / "native/magma.c", tree / "src/tpm2/crypto/openssl/magma.c")
    source = (tree / "src/tpm2/crypto/openssl/magma.c").read_text(encoding="utf-8")
    source = "#define MAGMA_NO_MAIN\n" + source
    (tree / "src/tpm2/crypto/openssl/magma.c").write_text(source, encoding="utf-8")


def main() -> None:
    tree = Path(sys.argv[1])
    patch(tree)
    print(f"patched {tree}")


if __name__ == "__main__":
    main()
