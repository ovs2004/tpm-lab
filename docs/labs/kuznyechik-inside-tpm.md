# Кузнечик внутри TPM

Блок написан по ГОСТ Р 34.12-2015 и сверен с контрольным примером RFC 7801
`7f679d90bebc24305a468d42b9d4edcd`. Режим CTR — гаммирование ГОСТ Р 34.13-2015
при s = n. Код не взят из посторонней библиотеки: Python и C сошлись на
этом векторе до встройки в `libtpms`.

Статус: в образе `tpm-lab-kuznyechik` ключ создаёт TPM и наружу не
отдаёт, а документ шифрует `TPM2_EncryptDecrypt2`. Обычный образ
`tpm-lab-pytss` по-прежнему шифрует в процессе: ключ приходит из
GetRandom. В том образе среди симметричных шифров только AES и Camellia.

## Где считаются AES и Camellia

```text
tpm2_getcap algorithms
TPM2_EncryptDecrypt
  -> TPM2-TSS          имена и номера алгоритмов, разбор ответа
    -> swtpm           процесс TPM
      -> libtpms       реализация команд
           -> OpenSSL  AES и Camellia
```

Номер AES в реестре TCG — `0x0006`, Camellia — `0x0026`. `libtpms`
включает их флагами в `TpmProfile.h` и выбирает функцию в `CryptSym`.
Команда `tpm2_getcap algorithms` печатает то, что TPM перечислил в
ответе на `TPM2_GetCapability`.

У Кузнечика такого номера в реестре нет. В OpenSSL, с которым собран
обычный `libtpms`, этого шифра тоже нет. Поэтому одного флага, как
при включении Camellia в 2021 году, недостаточно: блочную функцию
нужно добавить в сборку самой библиотеки.

## Сборка

`infra/libtpms/apply_kuznyechik.py` копирует `native/kuznyechik.c` в
дерево `libtpms` 0.10.1 и заводит локальный номер `0x0024`. Это дырка
в заголовке этой версии, ниже `ALG_LAST`, и это не назначение TCG.
Реализованы ключ 256 бит и режим ECB. `swtpm` 0.10.1 собирается против
этой библиотеки. Профиль `default-v1` Кузнечика не включает, поэтому
`infra/libtpms/start-swtpm.sh` поднимает процесс с JSON-профилем, где
в списке алгоритмов есть `kuznyechik`.

`tpm2_getcap algorithms` имя не напечатает: таблица имён в системном
`tpm2-tss` номер `0x0024` не знает. `TPM2_GetCapability` через ESAPI
его возвращает. Кадры `Create`, `Load` и `EncryptDecrypt2` собраны
байтами, потому что тот же `tpm2-tss` не маршалит этот номер. В
`libtpms` для Кузнечика включены CTR, OFB, CBC, CFB и ECB.

```bash
docker build -t tpm-lab-kuznyechik -f infra/libtpms/Dockerfile .
docker run --rm tpm-lab-kuznyechik
```

```text
PASS checks: 9
FAIL checks: 0
KUZNYECHIK INSIDE TPM: PASS
```

Пять режимов сходятся с независимой реализацией на ключе RFC 7801,
включая блок ECB `7f679d90bebc24305a468d42b9d4edcd`.

Сервис образа создаёт ключ командой `TPM2_Create`: в ответе нет 32
байт ключа, только завёрнутый объект. Документ уходит в
`EncryptDecrypt2` в режиме CTR. Политика объекта — PCR 16, поэтому
другая конфигурация получает `0x99d`. FAPI этот номер не маршалит,
HTTP-сервис образа ходит через ESAPI и сырые кадры.

```bash
docker run --rm -p 8765:8765 --entrypoint python3 tpm-lab-kuznyechik -m tpm_lab.vault_api
```

Тела `/v1/protect` и `/v1/open` те же, что у образа `tpm-lab-pytss`.
Профиль FAPI и гостевой `/dev/tpmrm0` к этой сборке не привязаны.

В том же образе рядом с Кузнечиком собрана Магма. Страница клиента
и номер `0x0011` описаны в [Магма и клиент модуля](magma-and-client.md).
