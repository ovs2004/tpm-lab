/* Магма, ГОСТ Р 34.12-2015, блок 64 бита, ключ 256 бит.
 * Та же блочная функция, что в src/tpm_lab/magma.py.
 * Сборка: gcc -O2 -Wall -Wextra -o magma-test native/magma.c
 */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

void Magma_encrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);
void Magma_decrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule);
int Magma_set_key(const unsigned char *key, int bits, unsigned char *schedule);
int Magma_crypt(int decrypt, unsigned mode, const unsigned char *key,
                unsigned char *iv, const unsigned char *in,
                unsigned char *out, int size);

/* π0..π7. Младшая тетрада — строка 0. */
static const uint8_t PI[8][16] = {
    {12, 4, 6, 2, 10, 5, 11, 9, 14, 8, 13, 7, 0, 3, 15, 1},
    {6, 8, 2, 3, 9, 10, 5, 12, 1, 14, 4, 7, 11, 13, 0, 15},
    {11, 3, 5, 8, 2, 15, 10, 13, 14, 1, 7, 4, 12, 9, 6, 0},
    {12, 8, 2, 1, 13, 4, 15, 6, 7, 0, 10, 5, 3, 14, 9, 11},
    {7, 15, 5, 10, 8, 1, 6, 13, 0, 9, 3, 14, 11, 4, 2, 12},
    {5, 13, 15, 6, 9, 2, 12, 10, 11, 7, 8, 1, 4, 3, 14, 0},
    {8, 14, 2, 5, 6, 9, 1, 12, 15, 4, 11, 0, 13, 10, 3, 7},
    {1, 7, 14, 13, 0, 5, 8, 3, 4, 15, 10, 6, 9, 12, 11, 2}
};

#ifndef MAGMA_NO_MAIN
static const uint8_t GOST_KEY[32] = {
    0xff, 0xee, 0xdd, 0xcc, 0xbb, 0xaa, 0x99, 0x88, 0x77, 0x66, 0x55, 0x44, 0x33, 0x22, 0x11, 0x00,
    0xf0, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8, 0xf9, 0xfa, 0xfb, 0xfc, 0xfd, 0xfe, 0xff
};
static const uint8_t GOST_PLAIN[8] = {0xfe, 0xdc, 0xba, 0x98, 0x76, 0x54, 0x32, 0x10};
static const uint8_t GOST_CIPHER[8] = {0x4e, 0xe9, 0x01, 0xe5, 0xc2, 0xd8, 0xca, 0x3d};
#endif

static uint32_t load_be(const uint8_t *p) {
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
}

static void store_be(uint8_t *p, uint32_t value) {
    p[0] = (uint8_t)(value >> 24);
    p[1] = (uint8_t)(value >> 16);
    p[2] = (uint8_t)(value >> 8);
    p[3] = (uint8_t)value;
}

static uint32_t rot11(uint32_t value) {
    return (value << 11) | (value >> 21);
}

static uint32_t substitute(uint32_t value) {
    uint32_t result = 0;
    for (int index = 0; index < 8; index++) {
        unsigned nibble = (value >> (4 * index)) & 0xF;
        result |= (uint32_t)PI[index][nibble] << (4 * index);
    }
    return result;
}

static uint32_t g(uint32_t half, uint32_t subkey) {
    return rot11(substitute(half + subkey));
}

static void schedule_of(const uint8_t key[32], uint32_t keys[32]) {
    uint32_t parts[8];
    for (int index = 0; index < 8; index++) {
        parts[index] = load_be(key + 4 * index);
    }
    for (int index = 0; index < 24; index++) {
        keys[index] = parts[index % 8];
    }
    for (int index = 0; index < 8; index++) {
        keys[24 + index] = parts[7 - index];
    }
}

static void feistel(const uint32_t keys[32], const uint8_t in[8], uint8_t out[8]) {
    uint32_t left = load_be(in);
    uint32_t right = load_be(in + 4);
    for (int index = 0; index < 31; index++) {
        uint32_t next = left ^ g(right, keys[index]);
        left = right;
        right = next;
    }
    left ^= g(right, keys[31]);
    store_be(out, left);
    store_be(out + 4, right);
}

static void encrypt_block(const uint8_t key[32], const uint8_t in[8], uint8_t out[8]) {
    uint32_t keys[32];
    schedule_of(key, keys);
    feistel(keys, in, out);
}

static void decrypt_block(const uint8_t key[32], const uint8_t in[8], uint8_t out[8]) {
    uint32_t keys[32];
    uint32_t reversed[32];
    schedule_of(key, keys);
    for (int index = 0; index < 32; index++) {
        reversed[index] = keys[31 - index];
    }
    feistel(reversed, in, out);
}

static void inc_block(uint8_t block[8]) {
    for (int i = 7; i >= 0; i--) {
        block[i] = (uint8_t)(block[i] + 1);
        if (block[i] != 0) {
            return;
        }
    }
}

/* Режимы TPM: CTR 0x40, OFB 0x41, CBC 0x42, CFB 0x43, ECB 0x44.
 * 0 — успех, 1 — длина не кратна блоку, 2 — режим не поддержан.
 */
int Magma_crypt(int decrypt, unsigned mode, const unsigned char *key,
                unsigned char *iv, const unsigned char *in,
                unsigned char *out, int size) {
    if (size < 0) {
        return 2;
    }
    if ((mode == 0x42 || mode == 0x44) && (size % 8) != 0) {
        return 1;
    }
    while (size > 0) {
        int take = size < 8 ? size : 8;
        uint8_t tmp[8];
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
            for (; i < 8 && size < 8; i++) {
                *cursor++ = 0;
            }
        } else if (mode == 0x42) {
            if (decrypt) {
                memcpy(tmp, in, 8);
                decrypt_block(key, tmp, out);
                for (i = 0; i < 8; i++) {
                    out[i] ^= iv[i];
                    iv[i] = tmp[i];
                }
            } else {
                for (i = 0; i < 8; i++) {
                    tmp[i] = (uint8_t)(in[i] ^ iv[i]);
                }
                encrypt_block(key, tmp, iv);
                memcpy(out, iv, 8);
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

void Magma_encrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule) {
    encrypt_block(schedule, in, out);
}

void Magma_decrypt(const unsigned char *in, unsigned char *out, const unsigned char *schedule) {
    decrypt_block(schedule, in, out);
}

int Magma_set_key(const unsigned char *key, int bits, unsigned char *schedule) {
    if (bits != 256) {
        return -1;
    }
    memcpy(schedule, key, 32);
    return 0;
}

#ifndef MAGMA_NO_MAIN
static int fail(const char *message) {
    fprintf(stderr, "FAIL %s\n", message);
    return 1;
}

static void print_hex(const uint8_t *data, size_t len) {
    for (size_t i = 0; i < len; i++) {
        printf("%02x", data[i]);
    }
    printf("\n");
}

int main(void) {
    uint8_t cipher[8];
    uint8_t plain[8];
    uint8_t ctr_iv[8] = {0xf8, 0xf9, 0xfa, 0xfb, 0xfc, 0xfd, 0xfe, 0xff};
    uint8_t other_iv[8] = {0, 1, 2, 3, 4, 5, 6, 7};
    uint8_t out[8];
    unsigned modes[5] = {0x40, 0x41, 0x42, 0x43, 0x44};
    const char *names[5] = {"CTR", "OFB", "CBC", "CFB", "ECB"};
    static const uint8_t expect[5][8] = {
        {0x93, 0xab, 0xb9, 0xc2, 0x36, 0x92, 0x92, 0x31},
        {0xa6, 0xba, 0xeb, 0xbd, 0xfc, 0xe9, 0x36, 0x54},
        {0x97, 0x73, 0x24, 0xb1, 0xad, 0xa2, 0xb5, 0x84},
        {0xa6, 0xba, 0xeb, 0xbd, 0xfc, 0xe9, 0x36, 0x54},
        {0x4e, 0xe9, 0x01, 0xe5, 0xc2, 0xd8, 0xca, 0x3d}
    };

    encrypt_block(GOST_KEY, GOST_PLAIN, cipher);
    decrypt_block(GOST_KEY, GOST_CIPHER, plain);
    if (memcmp(cipher, GOST_CIPHER, 8) != 0 || memcmp(plain, GOST_PLAIN, 8) != 0) {
        return fail("GOST R 34.12-2015");
    }
    printf("GOST R 34.12-2015 PASS ");
    print_hex(cipher, 8);

    for (int index = 0; index < 5; index++) {
        uint8_t iv[8];
        uint8_t back[8];
        memcpy(iv, index == 0 ? ctr_iv : other_iv, 8);
        if (Magma_crypt(0, modes[index], GOST_KEY, iv, GOST_PLAIN, out, 8) != 0) {
            return fail(names[index]);
        }
        if (memcmp(out, expect[index], 8) != 0) {
            printf("%s ", names[index]);
            print_hex(out, 8);
            return fail("selftest vector");
        }
        memcpy(iv, index == 0 ? ctr_iv : other_iv, 8);
        if (Magma_crypt(1, modes[index], GOST_KEY, iv, out, back, 8) != 0 ||
            memcmp(back, GOST_PLAIN, 8) != 0) {
            return fail("selftest decrypt");
        }
        printf("%s ", names[index]);
        print_hex(out, 8);
    }
    return 0;
}
#endif
