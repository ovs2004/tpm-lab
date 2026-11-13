/* Кузнечик, ГОСТ Р 34.12-2015, и гаммирование ГОСТ Р 34.13-2015 при s = n.
 * Та же блочная функция, что в src/tpm_lab/kuznyechik.py.
 * Сборка: gcc -O2 -Wall -Wextra -o kuznyechik-test native/kuznyechik.c
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

void Kuznyechik_encrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);
void Kuznyechik_decrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);
int Kuznyechik_set_key(const unsigned char *key, int bits, unsigned char *schedule);
int Kuznyechik_crypt(int decrypt, unsigned mode, const unsigned char *key,
                     unsigned char *iv, const unsigned char *in,
                     unsigned char *out, int size);

static const uint8_t PI[256] = {
    0xFC, 0xEE, 0xDD, 0x11, 0xCF, 0x6E, 0x31, 0x16, 0xFB, 0xC4, 0xFA, 0xDA, 0x23, 0xC5, 0x04, 0x4D,
    0xE9, 0x77, 0xF0, 0xDB, 0x93, 0x2E, 0x99, 0xBA, 0x17, 0x36, 0xF1, 0xBB, 0x14, 0xCD, 0x5F, 0xC1,
    0xF9, 0x18, 0x65, 0x5A, 0xE2, 0x5C, 0xEF, 0x21, 0x81, 0x1C, 0x3C, 0x42, 0x8B, 0x01, 0x8E, 0x4F,
    0x05, 0x84, 0x02, 0xAE, 0xE3, 0x6A, 0x8F, 0xA0, 0x06, 0x0B, 0xED, 0x98, 0x7F, 0xD4, 0xD3, 0x1F,
    0xEB, 0x34, 0x2C, 0x51, 0xEA, 0xC8, 0x48, 0xAB, 0xF2, 0x2A, 0x68, 0xA2, 0xFD, 0x3A, 0xCE, 0xCC,
    0xB5, 0x70, 0x0E, 0x56, 0x08, 0x0C, 0x76, 0x12, 0xBF, 0x72, 0x13, 0x47, 0x9C, 0xB7, 0x5D, 0x87,
    0x15, 0xA1, 0x96, 0x29, 0x10, 0x7B, 0x9A, 0xC7, 0xF3, 0x91, 0x78, 0x6F, 0x9D, 0x9E, 0xB2, 0xB1,
    0x32, 0x75, 0x19, 0x3D, 0xFF, 0x35, 0x8A, 0x7E, 0x6D, 0x54, 0xC6, 0x80, 0xC3, 0xBD, 0x0D, 0x57,
    0xDF, 0xF5, 0x24, 0xA9, 0x3E, 0xA8, 0x43, 0xC9, 0xD7, 0x79, 0xD6, 0xF6, 0x7C, 0x22, 0xB9, 0x03,
    0xE0, 0x0F, 0xEC, 0xDE, 0x7A, 0x94, 0xB0, 0xBC, 0xDC, 0xE8, 0x28, 0x50, 0x4E, 0x33, 0x0A, 0x4A,
    0xA7, 0x97, 0x60, 0x73, 0x1E, 0x00, 0x62, 0x44, 0x1A, 0xB8, 0x38, 0x82, 0x64, 0x9F, 0x26, 0x41,
    0xAD, 0x45, 0x46, 0x92, 0x27, 0x5E, 0x55, 0x2F, 0x8C, 0xA3, 0xA5, 0x7D, 0x69, 0xD5, 0x95, 0x3B,
    0x07, 0x58, 0xB3, 0x40, 0x86, 0xAC, 0x1D, 0xF7, 0x30, 0x37, 0x6B, 0xE4, 0x88, 0xD9, 0xE7, 0x89,
    0xE1, 0x1B, 0x83, 0x49, 0x4C, 0x3F, 0xF8, 0xFE, 0x8D, 0x53, 0xAA, 0x90, 0xCA, 0xD8, 0x85, 0x61,
    0x20, 0x71, 0x67, 0xA4, 0x2D, 0x2B, 0x09, 0x5B, 0xCB, 0x9B, 0x25, 0xD0, 0xBE, 0xE5, 0x6C, 0x52,
    0x59, 0xA6, 0x74, 0xD2, 0xE6, 0xF4, 0xB4, 0xC0, 0xD1, 0x66, 0xAF, 0xC2, 0x39, 0x4B, 0x63, 0xB6
};

static const uint8_t PI_INV[256] = {
    0xA5, 0x2D, 0x32, 0x8F, 0x0E, 0x30, 0x38, 0xC0, 0x54, 0xE6, 0x9E, 0x39, 0x55, 0x7E, 0x52, 0x91,
    0x64, 0x03, 0x57, 0x5A, 0x1C, 0x60, 0x07, 0x18, 0x21, 0x72, 0xA8, 0xD1, 0x29, 0xC6, 0xA4, 0x3F,
    0xE0, 0x27, 0x8D, 0x0C, 0x82, 0xEA, 0xAE, 0xB4, 0x9A, 0x63, 0x49, 0xE5, 0x42, 0xE4, 0x15, 0xB7,
    0xC8, 0x06, 0x70, 0x9D, 0x41, 0x75, 0x19, 0xC9, 0xAA, 0xFC, 0x4D, 0xBF, 0x2A, 0x73, 0x84, 0xD5,
    0xC3, 0xAF, 0x2B, 0x86, 0xA7, 0xB1, 0xB2, 0x5B, 0x46, 0xD3, 0x9F, 0xFD, 0xD4, 0x0F, 0x9C, 0x2F,
    0x9B, 0x43, 0xEF, 0xD9, 0x79, 0xB6, 0x53, 0x7F, 0xC1, 0xF0, 0x23, 0xE7, 0x25, 0x5E, 0xB5, 0x1E,
    0xA2, 0xDF, 0xA6, 0xFE, 0xAC, 0x22, 0xF9, 0xE2, 0x4A, 0xBC, 0x35, 0xCA, 0xEE, 0x78, 0x05, 0x6B,
    0x51, 0xE1, 0x59, 0xA3, 0xF2, 0x71, 0x56, 0x11, 0x6A, 0x89, 0x94, 0x65, 0x8C, 0xBB, 0x77, 0x3C,
    0x7B, 0x28, 0xAB, 0xD2, 0x31, 0xDE, 0xC4, 0x5F, 0xCC, 0xCF, 0x76, 0x2C, 0xB8, 0xD8, 0x2E, 0x36,
    0xDB, 0x69, 0xB3, 0x14, 0x95, 0xBE, 0x62, 0xA1, 0x3B, 0x16, 0x66, 0xE9, 0x5C, 0x6C, 0x6D, 0xAD,
    0x37, 0x61, 0x4B, 0xB9, 0xE3, 0xBA, 0xF1, 0xA0, 0x85, 0x83, 0xDA, 0x47, 0xC5, 0xB0, 0x33, 0xFA,
    0x96, 0x6F, 0x6E, 0xC2, 0xF6, 0x50, 0xFF, 0x5D, 0xA9, 0x8E, 0x17, 0x1B, 0x97, 0x7D, 0xEC, 0x58,
    0xF7, 0x1F, 0xFB, 0x7C, 0x09, 0x0D, 0x7A, 0x67, 0x45, 0x87, 0xDC, 0xE8, 0x4F, 0x1D, 0x4E, 0x04,
    0xEB, 0xF8, 0xF3, 0x3E, 0x3D, 0xBD, 0x8A, 0x88, 0xDD, 0xCD, 0x0B, 0x13, 0x98, 0x02, 0x93, 0x80,
    0x90, 0xD0, 0x24, 0x34, 0xCB, 0xED, 0xF4, 0xCE, 0x99, 0x10, 0x44, 0x40, 0x92, 0x3A, 0x01, 0x26,
    0x12, 0x1A, 0x48, 0x68, 0xF5, 0x81, 0x8B, 0xC7, 0xD6, 0x20, 0x0A, 0x08, 0x00, 0x4C, 0xD7, 0x74
};

static const uint8_t LVEC[16] = {
    0x94, 0x20, 0x85, 0x10, 0xC2, 0xC0, 0x01, 0xFB,
    0x01, 0xC0, 0xC2, 0x10, 0x85, 0x20, 0x94, 0x01
};

#ifndef KUZNYECHIK_NO_MAIN
static const uint8_t RFC_KEY[32] = {
    0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF, 0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77,
    0xFE, 0xDC, 0xBA, 0x98, 0x76, 0x54, 0x32, 0x10, 0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD, 0xEF
};
static const uint8_t RFC_PLAIN[16] = {
    0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x00, 0xFF, 0xEE, 0xDD, 0xCC, 0xBB, 0xAA, 0x99, 0x88
};
static const uint8_t RFC_CIPHER[16] = {
    0x7F, 0x67, 0x9D, 0x90, 0xBE, 0xBC, 0x24, 0x30, 0x5A, 0x46, 0x8D, 0x42, 0xB9, 0xD4, 0xED, 0xCD
};
#endif

static uint8_t mul(uint8_t left, uint8_t right) {
    uint8_t result = 0;
    while (right) {
        if (right & 1) {
            result ^= left;
        }
        left = (uint8_t)(((left << 1) & 0xFF) ^ ((left & 0x80) ? 0xC3 : 0));
        right >>= 1;
    }
    return result;
}

static void xor_block(uint8_t out[16], const uint8_t *left, const uint8_t *right) {
    for (int i = 0; i < 16; i++) {
        out[i] = (uint8_t)(left[i] ^ right[i]);
    }
}

static void s_map(uint8_t block[16]) {
    for (int i = 0; i < 16; i++) {
        block[i] = PI[block[i]];
    }
}

static void s_inv(uint8_t block[16]) {
    for (int i = 0; i < 16; i++) {
        block[i] = PI_INV[block[i]];
    }
}

static void l_map(uint8_t state[16]) {
    for (int round = 0; round < 16; round++) {
        uint8_t value = state[15];
        for (int index = 14; index >= 0; index--) {
            state[index + 1] = state[index];
            value ^= mul(state[index], LVEC[index]);
        }
        state[0] = value;
    }
}

static void l_inv(uint8_t state[16]) {
    for (int round = 0; round < 16; round++) {
        uint8_t value = state[0];
        for (int index = 0; index < 15; index++) {
            state[index] = state[index + 1];
            value ^= mul(state[index], LVEC[index]);
        }
        state[15] = value;
    }
}

static void round_keys(const uint8_t key[32], uint8_t keys[10][16]) {
    uint8_t left[16], right[16];
    memcpy(left, key, 16);
    memcpy(right, key + 16, 16);
    memcpy(keys[0], left, 16);
    memcpy(keys[1], right, 16);
    int stored = 2;
    for (int index = 1; index <= 32; index++) {
        uint8_t constant[16] = {0};
        uint8_t mixed[16];
        uint8_t updated[16];
        constant[15] = (uint8_t)index;
        memcpy(mixed, constant, 16);
        l_map(mixed);
        xor_block(updated, left, mixed);
        s_map(updated);
        l_map(updated);
        for (int i = 0; i < 16; i++) {
            updated[i] ^= right[i];
        }
        memcpy(right, left, 16);
        memcpy(left, updated, 16);
        if (index % 8 == 0) {
            memcpy(keys[stored++], left, 16);
            memcpy(keys[stored++], right, 16);
        }
    }
}

static void encrypt_block(const uint8_t key[32], const uint8_t in[16], uint8_t out[16]) {
    uint8_t keys[10][16];
    uint8_t state[16];
    round_keys(key, keys);
    memcpy(state, in, 16);
    for (int round = 0; round < 9; round++) {
        xor_block(state, state, keys[round]);
        s_map(state);
        l_map(state);
    }
    xor_block(out, state, keys[9]);
}

static void decrypt_block(const uint8_t key[32], const uint8_t in[16], uint8_t out[16]) {
    uint8_t keys[10][16];
    uint8_t state[16];
    round_keys(key, keys);
    xor_block(state, in, keys[9]);
    for (int round = 8; round >= 0; round--) {
        l_inv(state);
        s_inv(state);
        xor_block(state, state, keys[round]);
    }
    memcpy(out, state, 16);
}

static void inc_block(uint8_t block[16]) {
    for (int i = 15; i >= 0; i--) {
        block[i] = (uint8_t)(block[i] + 1);
        if (block[i] != 0) {
            return;
        }
    }
}

/* Режимы TPM: CTR 0x40, OFB 0x41, CBC 0x42, CFB 0x43, ECB 0x44.
 * 0 — успех, 1 — длина не кратна блоку, 2 — режим не поддержан.
 */
int Kuznyechik_crypt(int decrypt, unsigned mode, const unsigned char *key,
                     unsigned char *iv, const unsigned char *in,
                     unsigned char *out, int size) {
    if (size < 0) {
        return 2;
    }
    if ((mode == 0x42 || mode == 0x44) && (size % 16) != 0) {
        return 1;
    }
    while (size > 0) {
        int take = size < 16 ? size : 16;
        uint8_t tmp[16];
        int i;
        if (mode == 0x40) {
            encrypt_block(key, iv, tmp);
            inc_block(iv);
            for (i = 0; i < take; i++) {
                out[i] = (uint8_t)(in[i] ^ tmp[i]);
            }
        } else if (mode == 0x41) {
            encrypt_block(key, iv, iv);
            for (i = 0; i < take; i++) {
                out[i] = (uint8_t)(in[i] ^ iv[i]);
            }
        } else if (mode == 0x43) {
            uint8_t *cursor;
            encrypt_block(key, iv, tmp);
            cursor = iv;
            for (i = 0; i < take; i++) {
                uint8_t cipher = decrypt ? in[i] : (uint8_t)(in[i] ^ tmp[i]);
                out[i] = decrypt ? (uint8_t)(tmp[i] ^ in[i]) : cipher;
                *cursor++ = decrypt ? in[i] : cipher;
            }
            for (; i < 16 && size < 16; i++) {
                *cursor++ = 0;
            }
        } else if (mode == 0x42) {
            if (decrypt) {
                memcpy(tmp, in, 16);
                decrypt_block(key, tmp, out);
                for (i = 0; i < 16; i++) {
                    out[i] ^= iv[i];
                    iv[i] = tmp[i];
                }
            } else {
                for (i = 0; i < 16; i++) {
                    tmp[i] = (uint8_t)(in[i] ^ iv[i]);
                }
                encrypt_block(key, tmp, iv);
                memcpy(out, iv, 16);
            }
        } else if (mode == 0x44) {
            if (decrypt) {
                decrypt_block(key, in, out);
            } else {
                encrypt_block(key, in, out);
            }
        } else {
            return 2;
        }
        in += take;
        out += take;
        size -= take;
    }
    return 0;
}

#ifndef KUZNYECHIK_NO_MAIN

static void crypt_ctr(const uint8_t key[32], const uint8_t iv[16], const uint8_t *data, size_t len, uint8_t *out) {
    uint8_t counter[16];
    size_t offset = 0;
    memcpy(counter, iv, 16);
    while (offset < len) {
        uint8_t gamma[16];
        size_t chunk = len - offset;
        if (chunk > 16) {
            chunk = 16;
        }
        encrypt_block(key, counter, gamma);
        for (size_t i = 0; i < chunk; i++) {
            out[offset + i] = (uint8_t)(data[offset + i] ^ gamma[i]);
        }
        offset += chunk;
        inc_block(counter);
    }
}
#endif

void Kuznyechik_encrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule) {
    encrypt_block(schedule, in, out);
}

void Kuznyechik_decrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule) {
    decrypt_block(schedule, in, out);
}

int Kuznyechik_set_key(const unsigned char *key, int bits, unsigned char *schedule) {
    if (bits != 256) {
        return -1;
    }
    memcpy(schedule, key, 32);
    return 0;
}

#ifndef KUZNYECHIK_NO_MAIN
static int fail(const char *message) {
    fprintf(stderr, "FAIL %s\n", message);
    return 1;
}

int main(void) {
    uint8_t cipher[16];
    uint8_t plain[16];
    static const uint8_t sample_iv[16] = {
        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15
    };
    static const char sample_plain[] = "config-bound record";
    static const uint8_t sample_cipher[] = {
        0xC4, 0xC2, 0xC6, 0xBE, 0xBC, 0x02, 0xB9, 0xE4, 0x3C, 0x2F,
        0xAD, 0xAB, 0x0D, 0xF6, 0x13, 0x73, 0xC9, 0x20, 0x69
    };
    uint8_t sample_out[sizeof(sample_plain) - 1];
    uint8_t sample_back[sizeof(sample_plain) - 1];

    encrypt_block(RFC_KEY, RFC_PLAIN, cipher);
    decrypt_block(RFC_KEY, RFC_CIPHER, plain);
    if (memcmp(cipher, RFC_CIPHER, 16) != 0 || memcmp(plain, RFC_PLAIN, 16) != 0) {
        return fail("RFC 7801");
    }
    printf("RFC 7801 PASS\n");

    crypt_ctr(RFC_KEY, sample_iv, (const uint8_t *)sample_plain, sizeof(sample_out), sample_out);
    crypt_ctr(RFC_KEY, sample_iv, sample_cipher, sizeof(sample_out), sample_back);
    if (memcmp(sample_out, sample_cipher, sizeof(sample_out)) != 0) {
        return fail("CTR sample");
    }
    if (memcmp(sample_back, sample_plain, sizeof(sample_out)) != 0) {
        return fail("CTR roundtrip");
    }
    printf("CTR PASS ");
    for (size_t i = 0; i < sizeof(sample_out); i++) {
        printf("%02x", sample_out[i]);
    }
    printf("\n");
    return 0;
}
#endif
