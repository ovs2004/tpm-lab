#!/usr/bin/env bash
set -euo pipefail

TPM_STATE_DIR="${TPM_STATE_DIR:-/tmp/tpmstate}"
TPM_HOST="${TPM_HOST:-127.0.0.1}"
TPM_PORT="${TPM_PORT:-2321}"
TPM_CTRL_PORT="${TPM_CTRL_PORT:-2322}"
PROFILE="${TPM_PROFILE:-/usr/local/share/tpm-lab/kuznyechik-profile.json}"

export TPM2TOOLS_TCTI="${TPM2TOOLS_TCTI:-swtpm:host=${TPM_HOST},port=${TPM_PORT}}"

pkill swtpm >/dev/null 2>&1 || true
rm -rf "$TPM_STATE_DIR"
mkdir -p "$TPM_STATE_DIR" "$(dirname "$PROFILE")"

# default-v1 не включает локальный номер. Профиль custom перечисляет его явно.
cat > "$PROFILE" << 'EOF'
{
  "Name": "custom",
  "StateFormatLevel": 7,
  "Algorithms": "rsa,rsa-min-size=1024,tdes,tdes-min-size=128,sha1,hmac,aes,aes-min-size=128,mgf1,keyedhash,xor,sha256,sha384,sha512,null,rsassa,rsaes,rsapss,oaep,ecdsa,ecdh,ecdaa,sm2,ecschnorr,ecmqv,kdf1-sp800-56a,kdf2,kdf1-sp800-108,ecc,ecc-min-size=192,ecc-nist,ecc-bn,ecc-sm2-p256,symcipher,camellia,camellia-min-size=128,kuznyechik,magma,cmac,ctr,ofb,cbc,cfb,ecb"
}
EOF

swtpm socket \
  --tpm2 \
  --tpmstate dir="$TPM_STATE_DIR" \
  --server type=tcp,port="$TPM_PORT",bindaddr="$TPM_HOST" \
  --ctrl type=tcp,port="$TPM_CTRL_PORT",bindaddr="$TPM_HOST" \
  --flags not-need-init,startup-clear \
  --profile "file=${PROFILE}" \
  --daemon

for _ in $(seq 1 50); do
    if tpm2_getcap properties-fixed >/dev/null 2>&1; then
        echo "[READY] swtpm TPM 2.0 is reachable via $TPM2TOOLS_TCTI"
        exit 0
    fi
    sleep 0.1
done

echo "[ERROR] swtpm did not become ready" >&2
exit 1
