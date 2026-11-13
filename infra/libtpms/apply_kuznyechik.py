#!/usr/bin/env python3
"""Подставляет Кузнечик в дерево libtpms 0.10.x.

Номер 0x0024 в этом дереве свободен. В реестре TCG за Кузнечиком он не
закреплён: это локальный номер, чтобы кадр команды дошёл до новой функции.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALG = "0x0024"


def replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"anchor missing in {path}: {old[:80]!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def patch(tree: Path) -> None:
    profile = tree / "src/tpm2/TpmProfile_Common.h"
    replace(
        profile,
        "#define ALG_CAMELLIA                ALG_YES\n",
        "#define ALG_CAMELLIA                ALG_YES\n"
        "#define ALG_KUZNYECHIK              ALG_YES\n"
        "#define     KUZNYECHIK_256              (YES * ALG_KUZNYECHIK)\n",
    )
    replace(
        profile,
        "#define ALG_SYMCIPHER               (ALG_AES || ALG_SM4 || ALG_CAMELLIA)\n",
        "#define ALG_SYMCIPHER               (ALG_AES || ALG_SM4 || ALG_CAMELLIA || ALG_KUZNYECHIK)\n",
    )

    defines = tree / "src/tpm2/TpmAlgorithmDefines.h"
    replace(
        defines,
        "// 1:19 - Defines for CAMELLIA Symmetric Cipher Algorithm Constants\n",
        "// Experimental Kuznyechik. Not a TCG registry assignment.\n"
        "#define KUZNYECHIK_KEY_SIZES_BITS           (256 * KUZNYECHIK_256)\n"
        "#if KUZNYECHIK_256\n"
        "#   define KUZNYECHIK_MAX_KEY_SIZE_BITS    256\n"
        "#else\n"
        "#   define KUZNYECHIK_MAX_KEY_SIZE_BITS    0\n"
        "#endif\n"
        "#define MAX_KUZNYECHIK_KEY_BITS            KUZNYECHIK_MAX_KEY_SIZE_BITS\n"
        "#define MAX_KUZNYECHIK_KEY_BYTES           ((KUZNYECHIK_MAX_KEY_SIZE_BITS + 7) / 8)\n"
        "#define KUZNYECHIK_256_BLOCK_SIZE_BYTES    (KUZNYECHIK_256 * 16)\n"
        "#define KUZNYECHIK_BLOCK_SIZES             KUZNYECHIK_256_BLOCK_SIZE_BYTES\n"
        "#if ALG_KUZNYECHIK\n"
        "#   define KUZNYECHIK_MAX_BLOCK_SIZE       16\n"
        "#else\n"
        "#   define KUZNYECHIK_MAX_BLOCK_SIZE       0\n"
        "#endif\n"
        "#define MAX_KUZNYECHIK_BLOCK_SIZE_BYTES    KUZNYECHIK_MAX_BLOCK_SIZE\n"
        "// 1:19 - Defines for CAMELLIA Symmetric Cipher Algorithm Constants\n",
    )
    replace(
        defines,
        "(MAX(AES_MAX_KEY_SIZE_BITS,      MAX(CAMELLIA_MAX_KEY_SIZE_BITS,\t\\\n"
        "\t\t\t\t\t MAX(SM4_MAX_KEY_SIZE_BITS,      MAX(TDES_MAX_KEY_SIZE_BITS, \\\n"
        "\t\t\t\t\t\t\t\t\t     0)))))\n",
        "(MAX(AES_MAX_KEY_SIZE_BITS,      MAX(CAMELLIA_MAX_KEY_SIZE_BITS,\t\\\n"
        "\t\t\t\t\t MAX(KUZNYECHIK_MAX_KEY_SIZE_BITS, MAX(SM4_MAX_KEY_SIZE_BITS, MAX(TDES_MAX_KEY_SIZE_BITS, \\\n"
        "\t\t\t\t\t\t\t\t\t     0))))))\n",
    )

    types = tree / "src/tpm2/TpmTypes.h"
    replace(
        types,
        "#define     ALG_CAMELLIA_VALUE          0x0026\n",
        "#define     ALG_KUZNYECHIK_VALUE        " + ALG + "\n"
        "#define TPM_ALG_KUZNYECHIK              (TPM_ALG_ID)(ALG_KUZNYECHIK_VALUE)\n"
        "#define     ALG_CAMELLIA_VALUE          0x0026\n",
    )
    replace(
        types,
        "typedef  TPM_KEY_BITS       TPMI_CAMELLIA_KEY_BITS;\n",
        "typedef  TPM_KEY_BITS       TPMI_CAMELLIA_KEY_BITS;\n"
        "typedef  TPM_KEY_BITS       TPMI_KUZNYECHIK_KEY_BITS;\n",
    )
    replace(
        types,
        "#if \tALG_CAMELLIA\n    TPMI_CAMELLIA_KEY_BITS    camellia;\n#endif   // ALG_CAMELLIA\n    TPM_KEY_BITS              sym;\n",
        "#if \tALG_CAMELLIA\n    TPMI_CAMELLIA_KEY_BITS    camellia;\n#endif   // ALG_CAMELLIA\n"
        "#if \tALG_KUZNYECHIK\n    TPMI_KUZNYECHIK_KEY_BITS kuznyechik;\n#endif\n"
        "    TPM_KEY_BITS              sym;\n",
    )
    replace(
        types,
        "#if \tALG_CAMELLIA\n    TPMI_ALG_SYM_MODE       camellia;\n#endif   // ALG_CAMELLIA\n    TPMI_ALG_SYM_MODE       sym;\n",
        "#if \tALG_CAMELLIA\n    TPMI_ALG_SYM_MODE       camellia;\n#endif   // ALG_CAMELLIA\n"
        "#if \tALG_KUZNYECHIK\n    TPMI_ALG_SYM_MODE       kuznyechik;\n#endif\n"
        "    TPMI_ALG_SYM_MODE       sym;\n",
    )

    crypt = tree / "src/tpm2/crypto/CryptSym.h"
    replace(
        crypt,
        "#if ALG_CAMELLIA\n#  define IF_IMPLEMENTED_CAMELLIA(op) op(CAMELLIA, camellia)\n#else\n#  define IF_IMPLEMENTED_CAMELLIA(op)\n#endif\n",
        "#if ALG_CAMELLIA\n#  define IF_IMPLEMENTED_CAMELLIA(op) op(CAMELLIA, camellia)\n#else\n#  define IF_IMPLEMENTED_CAMELLIA(op)\n#endif\n"
        "#if ALG_KUZNYECHIK\n#  define IF_IMPLEMENTED_KUZNYECHIK(op) op(KUZNYECHIK, kuznyechik)\n#else\n#  define IF_IMPLEMENTED_KUZNYECHIK(op)\n#endif\n",
    )
    replace(
        crypt,
        "    IF_IMPLEMENTED_CAMELLIA(op)    \\\n    IF_IMPLEMENTED_TDES(op)\n",
        "    IF_IMPLEMENTED_CAMELLIA(op)    \\\n    IF_IMPLEMENTED_KUZNYECHIK(op) \\\n    IF_IMPLEMENTED_TDES(op)\n",
    )
    replace(
        crypt,
        "    IF_IMPLEMENTED_CAMELLIA(op)\t\t\t/* libtpms added end */\n",
        "    IF_IMPLEMENTED_CAMELLIA(op) \\\n    IF_IMPLEMENTED_KUZNYECHIK(op)\t\t\t/* libtpms added end */\n",
    )

    ossl = tree / "src/tpm2/crypto/openssl/TpmToOsslSym.h"
    replace(
        ossl,
        "#define TpmCryptFinalCAMELLIA            NULL // libtpms added\n",
        "#define TpmCryptFinalCAMELLIA            NULL // libtpms added\n\n"
        "typedef struct { unsigned char key[32]; } tpmKeyScheduleKUZNYECHIK;\n"
        "#define TpmCryptSetEncryptKeyKUZNYECHIK(key, keySizeInBits, schedule) \\\n"
        "    Kuznyechik_set_key((key), (keySizeInBits), (unsigned char *)(schedule))\n"
        "#define TpmCryptSetDecryptKeyKUZNYECHIK(key, keySizeInBits, schedule) \\\n"
        "    Kuznyechik_set_key((key), (keySizeInBits), (unsigned char *)(schedule))\n"
        "#define TpmCryptEncryptKUZNYECHIK Kuznyechik_encrypt\n"
        "#define TpmCryptDecryptKUZNYECHIK Kuznyechik_decrypt\n"
        "#define TpmCryptFinalKUZNYECHIK NULL\n"
        "int Kuznyechik_set_key(const unsigned char *key, int bits, unsigned char *schedule);\n"
        "void Kuznyechik_encrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);\n"
        "void Kuznyechik_decrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);\n"
        "int Kuznyechik_crypt(int decrypt, unsigned mode, const unsigned char *key, unsigned char *iv,\n"
        "                     const unsigned char *in, unsigned char *out, int size);\n",
    )

    sym = tree / "src/tpm2/crypto/openssl/CryptSym.c"
    hook = (
        "    if (algorithm == TPM_ALG_KUZNYECHIK) {\n"
        "        int rc;\n"
        "        if (keySizeInBits != 256 || blockSize != 16)\n"
        "            return TPM_RC_VALUE;\n"
        "        rc = Kuznyechik_crypt(0, mode, key, iv, dIn, dOut, dSize);\n"
        "        if (rc == 1)\n"
        "            return TPM_RC_SIZE;\n"
        "        if (rc != 0)\n"
        "            return TPM_RC_MODE;\n"
        "        return TPM_RC_SUCCESS;\n"
        "    }\n"
    )
    hook_dec = hook.replace("Kuznyechik_crypt(0,", "Kuznyechik_crypt(1,")
    replace(sym, "    evp_cipher = GetEVPCipher(algorithm, keySizeInBits, mode, key,\n                              keyToUse, &keyToUseLen);\n    if (evp_cipher == NULL)\n        return TPM_RC_FAILURE;\n\n    if (dIn == dOut) {", hook + "    evp_cipher = GetEVPCipher(algorithm, keySizeInBits, mode, key,\n                              keyToUse, &keyToUseLen);\n    if (evp_cipher == NULL)\n        return TPM_RC_FAILURE;\n\n    if (dIn == dOut) {")
    replace(sym, "    evp_cipher = GetEVPCipher(algorithm, keySizeInBits, mode, key,\n                              keyToUse, &keyToUseLen);\n    if (evp_cipher == NULL)\n        return TPM_RC_FAILURE;\n\n    /* a buffer with a 'safety margin' for EVP_DecryptUpdate */", hook_dec + "    evp_cipher = GetEVPCipher(algorithm, keySizeInBits, mode, key,\n                              keyToUse, &keyToUseLen);\n    if (evp_cipher == NULL)\n        return TPM_RC_FAILURE;\n\n    /* a buffer with a 'safety margin' for EVP_DecryptUpdate */")

    runtime = tree / "src/tpm2/RuntimeAlgorithm.c"
    replace(
        runtime,
        "static const struct KeySizes s_KeySizesCamellia[] = {\n",
        "static const struct KeySizes s_KeySizesKuznyechik[] = {\n"
        "    { .enabled = KUZNYECHIK_256, .size = 256, .stateFormatLevel = 1 },\n"
        "    { .enabled = false         , .size = 0  , .stateFormatLevel = 0 },\n"
        "};\n"
        "static const struct KeySizes s_KeySizesCamellia[] = {\n",
    )
    replace(
        runtime,
        '[TPM_ALG_CAMELLIA] = SYMMETRIC(ALG_CAMELLIA, "camellia", s_KeySizesCamellia, true, 1),\n',
        '[TPM_ALG_CAMELLIA] = SYMMETRIC(ALG_CAMELLIA, "camellia", s_KeySizesCamellia, true, 1),\n'
        '    [TPM_ALG_KUZNYECHIK] = SYMMETRIC(ALG_KUZNYECHIK, "kuznyechik", s_KeySizesKuznyechik, true, 1),\n',
    )

    cap = tree / "src/tpm2/AlgorithmCap.c"
    replace(
        cap,
        "#if ALG_CAMELLIA\n\t{TPM_ALG_CAMELLIA,       TPMA_ALGORITHM_INITIALIZER(0, 1, 0, 0, 0, 0, 0, 0, 0)},\n#endif\n",
        "#if ALG_CAMELLIA\n\t{TPM_ALG_CAMELLIA,       TPMA_ALGORITHM_INITIALIZER(0, 1, 0, 0, 0, 0, 0, 0, 0)},\n#endif\n"
        "#if ALG_KUZNYECHIK\n\t{TPM_ALG_KUZNYECHIK,     TPMA_ALGORITHM_INITIALIZER(0, 1, 0, 0, 0, 0, 0, 0, 0)},\n#endif\n",
    )

    tests = tree / "src/tpm2/AlgorithmTests.c"
    replace(
        tests,
        "    if(alg == TPM_ALG_AES || alg == TPM_ALG_SM4 || alg == TPM_ALG_CAMELLIA || alg == TPM_ALG_TDES)\n",
        "    if(alg == TPM_ALG_AES || alg == TPM_ALG_SM4 || alg == TPM_ALG_CAMELLIA || alg == TPM_ALG_TDES || alg == TPM_ALG_KUZNYECHIK)\n",
    )
    replace(
        tests,
        "\t\t  case TPM_ALG_CAMELLIA:  // libtpms activated\n#  endif\n",
        "\t\t  case TPM_ALG_CAMELLIA:  // libtpms activated\n#  endif\n"
        "#  if ALG_KUZNYECHIK\n\t\t  case TPM_ALG_KUZNYECHIK:\n#  endif\n",
    )

    selftest = tree / "src/tpm2/SelfTest.h"
    replace(
        selftest,
        "#define NUM_SYMS (AES_ENTRIES + SM4_ENTRIES + CAMELLIA_ENTRIES + TDES_ENTRIES)\n",
        "#define KUZNYECHIK_ENTRIES (KUZNYECHIK_256)\n"
        "#define NUM_SYMS (AES_ENTRIES + SM4_ENTRIES + CAMELLIA_ENTRIES + TDES_ENTRIES + KUZNYECHIK_ENTRIES)\n",
    )

    vectors = tree / "src/tpm2/SymmetricTest.h"
    replace(
        vectors,
        "const SYMMETRIC_TEST_VECTOR c_symTestValues[NUM_SYMS + 1] = {\n",
        "#if ALG_KUZNYECHIK\n"
        "static const BYTE key_KUZNYECHIK[32] = {\n"
        "    0x88,0x99,0xAA,0xBB,0xCC,0xDD,0xEE,0xFF,0x00,0x11,0x22,0x33,0x44,0x55,0x66,0x77,\n"
        "    0xFE,0xDC,0xBA,0x98,0x76,0x54,0x32,0x10,0x01,0x23,0x45,0x67,0x89,0xAB,0xCD,0xEF};\n"
        "static const BYTE dataIn_KUZNYECHIK[16] = {\n"
        "    0x11,0x22,0x33,0x44,0x55,0x66,0x77,0x00,0xFF,0xEE,0xDD,0xCC,0xBB,0xAA,0x99,0x88};\n"
        "static const BYTE dataOut_KUZNYECHIK_CTR[16] = {\n"
        "    0x85,0xBC,0xD8,0x9D,0x6B,0xAE,0xD8,0x9D,0xF1,0xAE,0x10,0x53,0x84,0x24,0x1C,0xA6};\n"
        "static const BYTE dataOut_KUZNYECHIK_OFB[16] = {\n"
        "    0xB6,0x8F,0x9B,0x9C,0x80,0x03,0xE3,0x86,0xAC,0xB4,0x1E,0x03,0x96,0x2E,0xEF,0x98};\n"
        "static const BYTE dataOut_KUZNYECHIK_CBC[16] = {\n"
        "    0x4D,0xDE,0xEA,0xCD,0xBE,0x5F,0x61,0x38,0x68,0x0A,0x77,0x7C,0x52,0x77,0x38,0xB0};\n"
        "static const BYTE dataOut_KUZNYECHIK_CFB[16] = {\n"
        "    0xB6,0x8F,0x9B,0x9C,0x80,0x03,0xE3,0x86,0xAC,0xB4,0x1E,0x03,0x96,0x2E,0xEF,0x98};\n"
        "static const BYTE dataOut_KUZNYECHIK_ECB[16] = {\n"
        "    0x7F,0x67,0x9D,0x90,0xBE,0xBC,0x24,0x30,0x5A,0x46,0x8D,0x42,0xB9,0xD4,0xED,0xCD};\n"
        "#endif\n"
        "const SYMMETRIC_TEST_VECTOR c_symTestValues[NUM_SYMS + 1] = {\n",
    )
    replace(
        vectors,
        "// libtpms added end\n    {0}};\n",
        "#if ALG_KUZNYECHIK\n"
        "    {TPM_ALG_KUZNYECHIK, 256, key_KUZNYECHIK, 16, sizeof(dataIn_KUZNYECHIK), dataIn_KUZNYECHIK,\n"
        "     {dataOut_KUZNYECHIK_CTR, dataOut_KUZNYECHIK_OFB, dataOut_KUZNYECHIK_CBC,\n"
        "      dataOut_KUZNYECHIK_CFB, dataOut_KUZNYECHIK_ECB}},\n"
        "#endif\n"
        "// libtpms added end\n    {0}};\n",
    )

    unmarshal = tree / "src/tpm2/Unmarshal.c"
    needle = "#if ALG_CAMELLIA\n\t  case TPM_ALG_CAMELLIA:\n#endif\n"
    text = unmarshal.read_text(encoding="utf-8")
    found = text.count(needle)
    if found < 2:
        raise SystemExit(f"sym unmarshal anchors missing: {found}")
    insert = needle + "#if ALG_KUZNYECHIK\n\t  case TPM_ALG_KUZNYECHIK:\n#endif\n"
    unmarshal.write_text(text.replace(needle, insert), encoding="utf-8")
    replace(
        unmarshal,
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\trc = TPMI_CAMELLIA_KEY_BITS_Unmarshal(&target->camellia, buffer, size);\n\tbreak;\n#endif\n",
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\trc = TPMI_CAMELLIA_KEY_BITS_Unmarshal(&target->camellia, buffer, size);\n\tbreak;\n#endif\n"
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\trc = TPMI_KUZNYECHIK_KEY_BITS_Unmarshal(&target->kuznyechik, buffer, size);\n\tbreak;\n#endif\n",
    )
    replace(
        unmarshal,
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\trc = TPMI_ALG_SYM_MODE_Unmarshal(&target->camellia, buffer, size, YES);\n\tbreak;\n#endif\n",
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\trc = TPMI_ALG_SYM_MODE_Unmarshal(&target->camellia, buffer, size, YES);\n\tbreak;\n#endif\n"
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\trc = TPMI_ALG_SYM_MODE_Unmarshal(&target->kuznyechik, buffer, size, YES);\n\tbreak;\n#endif\n",
    )
    replace(
        unmarshal,
        "#endif\n\n#if ALG_SM4\nTPM_RC\nTPMI_SM4_KEY_BITS_Unmarshal",
        "#endif\n\n#if ALG_KUZNYECHIK\nTPM_RC\nTPMI_KUZNYECHIK_KEY_BITS_Unmarshal(TPMI_KUZNYECHIK_KEY_BITS *target, BYTE **buffer, INT32 *size)\n{\n"
        "    TPM_RC rc = TPM_RC_SUCCESS;\n"
        "    if (rc == TPM_RC_SUCCESS)\n\trc = TPM_KEY_BITS_Unmarshal(target, buffer, size);\n"
        "    if (rc == TPM_RC_SUCCESS && *target != 256)\n\trc = TPM_RC_VALUE;\n"
        "    return rc;\n}\n#endif\n\n#if ALG_SM4\nTPM_RC\nTPMI_SM4_KEY_BITS_Unmarshal",
    )

    decl = tree / "src/tpm2/Unmarshal_fp.h"
    replace(
        decl,
        "    TPMI_CAMELLIA_KEY_BITS_Unmarshal(TPMI_CAMELLIA_KEY_BITS *target, BYTE **buffer, INT32 *size);\n",
        "    TPMI_CAMELLIA_KEY_BITS_Unmarshal(TPMI_CAMELLIA_KEY_BITS *target, BYTE **buffer, INT32 *size);\n"
        "#if ALG_KUZNYECHIK\n    TPM_RC\n    TPMI_KUZNYECHIK_KEY_BITS_Unmarshal(TPMI_KUZNYECHIK_KEY_BITS *target, BYTE **buffer, INT32 *size);\n#endif\n",
    )

    marshal = tree / "src/tpm2/Marshal.c"
    replace(
        marshal,
        "#endif         // libtpms added end\n\n/* Table 2:128 - Definition of TPMU_SYM_KEY_BITS Union (StructuresTable()) */\n",
        "#endif         // libtpms added end\n\n#if ALG_KUZNYECHIK\nUINT16\nTPMI_KUZNYECHIK_KEY_BITS_Marshal(TPMI_KUZNYECHIK_KEY_BITS *source, BYTE **buffer, INT32 *size)\n{\n"
        "    return TPM_KEY_BITS_Marshal(source, buffer, size);\n}\n#endif\n\n"
        "/* Table 2:128 - Definition of TPMU_SYM_KEY_BITS Union (StructuresTable()) */\n",
    )
    replace(
        marshal,
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\twritten += TPMI_CAMELLIA_KEY_BITS_Marshal(&source->camellia, buffer, size);\n\tbreak;\n#endif\n",
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\twritten += TPMI_CAMELLIA_KEY_BITS_Marshal(&source->camellia, buffer, size);\n\tbreak;\n#endif\n"
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\twritten += TPMI_KUZNYECHIK_KEY_BITS_Marshal(&source->kuznyechik, buffer, size);\n\tbreak;\n#endif\n",
    )
    replace(
        marshal,
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\twritten += TPMI_ALG_SYM_MODE_Marshal(&source->camellia, buffer, size);\n\tbreak;\n#endif\n",
        "#if ALG_CAMELLIA\n      case TPM_ALG_CAMELLIA:\n\twritten += TPMI_ALG_SYM_MODE_Marshal(&source->camellia, buffer, size);\n\tbreak;\n#endif\n"
        "#if ALG_KUZNYECHIK\n      case TPM_ALG_KUZNYECHIK:\n\twritten += TPMI_ALG_SYM_MODE_Marshal(&source->kuznyechik, buffer, size);\n\tbreak;\n#endif\n",
    )

    marshal_fp = tree / "src/tpm2/Marshal_fp.h"
    replace(
        marshal_fp,
        "    TPMI_CAMELLIA_KEY_BITS_Marshal(TPMI_CAMELLIA_KEY_BITS *source, BYTE **buffer, INT32 *size);\n",
        "    TPMI_CAMELLIA_KEY_BITS_Marshal(TPMI_CAMELLIA_KEY_BITS *source, BYTE **buffer, INT32 *size);\n"
        "#if ALG_KUZNYECHIK\n    UINT16\n    TPMI_KUZNYECHIK_KEY_BITS_Marshal(TPMI_KUZNYECHIK_KEY_BITS *source, BYTE **buffer, INT32 *size);\n#endif\n",
    )

    makefile = tree / "src/Makefile.am"
    replace(
        makefile,
        "\ttpm2/crypto/openssl/CryptSym.c \\\n",
        "\ttpm2/crypto/openssl/CryptSym.c \\\n\ttpm2/crypto/openssl/kuznyechik.c \\\n",
    )
    shutil.copyfile(ROOT / "native/kuznyechik.c", tree / "src/tpm2/crypto/openssl/kuznyechik.c")
    source = (tree / "src/tpm2/crypto/openssl/kuznyechik.c").read_text(encoding="utf-8")
    source = source.replace("static int fail", "int fail_unused")
    # The test main must not be linked into libtpms.
    source = "#define KUZNYECHIK_NO_MAIN\n" + source
    (tree / "src/tpm2/crypto/openssl/kuznyechik.c").write_text(source, encoding="utf-8")


def main() -> None:
    tree = Path(sys.argv[1])
    patch(tree)
    print(f"patched {tree}")


if __name__ == "__main__":
    main()
