FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

# ports.ubuntu.com отвечает 502. Зеркало нужно только чтобы собрать пакеты.
RUN set -eux; \
    if [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then \
        sed -i 's|http://ports.ubuntu.com/ubuntu-ports|http://mirror.yandex.ru/ubuntu-ports|g' /etc/apt/sources.list.d/ubuntu.sources; \
    fi; \
    ok=0; \
    for _ in 1 2 3 4 5; do \
        if apt-get update && apt-get -o Acquire::Retries=5 install -y \
            build-essential autoconf autoconf-archive automake libtool pkg-config \
            git ca-certificates libssl-dev libtasn1-6-dev gawk \
            libjson-glib-dev libgnutls28-dev expect socat \
            libseccomp-dev libfuse-dev libglib2.0-dev iproute2 \
            python3 python3-tpm2-pytss tpm2-tools openssl procps; then \
            ok=1; \
            break; \
        fi; \
        sleep 15; \
    done; \
    test "$ok" = 1; \
    rm -rf /var/lib/apt/lists/*

COPY native/kuznyechik.c /lab/native/kuznyechik.c
COPY native/magma.c /lab/native/magma.c
COPY infra/libtpms/apply_kuznyechik.py /lab/infra/libtpms/apply_kuznyechik.py
COPY infra/libtpms/apply_magma.py /lab/infra/libtpms/apply_magma.py

RUN git clone --depth 1 --branch v0.10.1 https://github.com/stefanberger/libtpms.git /tmp/libtpms \
    && python3 /lab/infra/libtpms/apply_kuznyechik.py /tmp/libtpms \
    && python3 /lab/infra/libtpms/apply_magma.py /tmp/libtpms \
    && cd /tmp/libtpms \
    && ./autogen.sh \
    && ./configure --with-tpm2 --prefix=/usr \
    && make -j"$(nproc)" \
    && make install \
    && ldconfig

RUN git clone --depth 1 --branch v0.10.1 https://github.com/stefanberger/swtpm.git /tmp/swtpm \
    && cd /tmp/swtpm \
    && ./autogen.sh \
    && ./configure --prefix=/usr --with-openssl \
    && make -j"$(nproc)" \
    && make install

COPY infra/libtpms/start-swtpm.sh /usr/local/bin/start-swtpm
COPY src/tpm_lab /lab/src/tpm_lab
COPY demos/samples /lab/demos/samples
COPY infra/libtpms/run-inside.sh /lab/run-inside.sh

RUN chmod +x /usr/local/bin/start-swtpm /lab/run-inside.sh

ENV TPM_LAB_KUZNYECHIK_TPM=1
ENV PYTHONPATH=/lab/src
ENV TSS2_TCTI=swtpm:host=127.0.0.1,port=2321
ENV TPM2TOOLS_TCTI=swtpm:host=127.0.0.1,port=2321
WORKDIR /lab

CMD ["/lab/run-inside.sh"]
