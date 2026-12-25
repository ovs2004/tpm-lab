# Source

`tpm_lab/` — операции TPM через TPM2-TSS.

`ops.py` — ESAPI (`tpm2-pytss`): random, hash, PCR, подпись, seal.
TCTI берётся из `TSS2_TCTI`. `fapi_ops.py` — те же действия, кроме
hash и GetCapability, командами `tss2`. `vault.py` собирает из них
хранилище: ключ Кузнечика запечатан к измерению конфигурации, документ
шифруется в процессе. `vault_api.py` публикует этот вариант как HTTP.
Образ `tpm-lab-kuznyechik` вместо этого создаёт ключ внутри TPM и
шифрует документ командой `EncryptDecrypt2`. В запросе можно выбрать
`kuznyechik` или `magma` и режим `ctr`, `ofb`, `cbc`, `cfb` или `ecb`.
Страница клиента — `vault_page.html`, её отдаёт тот же `vault_api`.
Разбор байтов документа — `present.py`. Примеры файлов страница берёт
из `demos/samples/`.

Кузнечик не входит в алгоритмы штатного `swtpm`. Блок есть в
`kuznyechik.py` и в `native/kuznyechik.c`. Магма — в `magma.py` и
`native/magma.c`, только в образе `tpm-lab-kuznyechik`.

Сборка и запуск: `infra/docker-tpm/Dockerfile.pytss`.
Прогон хранилища: `docker run --rm --entrypoint /lab/run-vault.sh tpm-lab-pytss`.
