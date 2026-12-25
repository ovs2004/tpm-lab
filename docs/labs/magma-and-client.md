# Магма и клиент модуля

Магма написана по ГОСТ Р 34.12-2015: блок 64 бита, ключ 256 бит.
Контрольный пример стандарта — открытый текст `fedcba9876543210` и
шифртекст `4ee901e5c2d8ca3d` на ключе

```text
ffeeddccbbaa99887766554433221100f0f1f2f3f4f5f6f7f8f9fafbfcfdfeff
```

Python в `src/tpm_lab/magma.py` и C в `native/magma.c` сходятся на этом
блоке. Режимы CTR, OFB, CBC, CFB и ECB — те же, что TPM уже считает
для Кузнечика. Гаммирование при s = n, как в ГОСТ Р 34.13-2015.

## Номер

`infra/libtpms/apply_magma.py` запускается после
`apply_kuznyechik.py` и копирует `native/magma.c` в дерево `libtpms`
0.10.1. Локальный номер `0x0011` — дырка заголовка между `NULL`
(`0x0010`) и `SM3` (`0x0012`). Он не равен `0x0024` и не взят из реестра
TCG. Профиль в `infra/libtpms/start-swtpm.sh` перечисляет `magma`,
иначе `TPM2_GetCapability` номер не вернёт.

Образ `tpm-lab-pytss` этой библиотекой не пользуется.

## Сборка

```bash
docker build -t tpm-lab-kuznyechik -f infra/libtpms/Dockerfile .
docker run --rm tpm-lab-kuznyechik
```

Раннер печатает `KUZNYECHIK INSIDE TPM: PASS` (9 PASS / 0 FAIL) и
отдельно `MAGMA INSIDE TPM: PASS`: контрольный блок и круговой тест
CTR, OFB, CBC, CFB, ECB.

## Сервис и страница

Ключ по-прежнему создаёт `TPM2_Create` с пустым секретным полем.
Документ шифрует `EncryptDecrypt2`. На странице выбирается режим CTR,
OFB, CBC, CFB или ECB; в бандле режим записан, открытие берёт его оттуда.
CBC и ECB дополняют последний блок. Политика объекта — PCR 16.

```bash
docker run --rm -p 8765:8765 --entrypoint python3 tpm-lab-kuznyechik -m tpm_lab.vault_api
```

Страница: `http://127.0.0.1:8765/`.

Закрытие. В журнале запроса стоят команды TPM и их коды: измерение PCR, `TPM2_Create`, `EncryptDecrypt2`, `TPM2_Sign`.

![Закрытие документа](figures/sprint-06-protect.png)

Открытие тем же файлом конфигурации возвращает документ. Проверка квитанции идёт по подписи, снятой TPM.

![Открытие документа](figures/sprint-06-open.png)

Если файл конфигурации другой, политика PCR не сходится. `EncryptDecrypt2` возвращает `0x99d`, HTTP — 403.

![Отказ политики PCR](figures/sprint-06-policy.png)

Снимки выше — страница Sprint 06. Текущий клиент, с выбором режима,
просмотром шифртекста и показом документа, описан в
[записке Sprint 07](client-page.md).

Поля страницы Sprint 06: файл конфигурации, файл документа, выбор
Кузнечик или Магма. «Закрыть» измеряет конфигурацию, создаёт ключ и
шифрует документ. Ссылка отдаёт шифртекст отдельным файлом. «Открыть»
берёт текущий файл конфигурации и бандл последнего закрытия.
«Подменить байт и открыть» меняет один байт шифртекста перед
открытием: квитанция не сходится, HTTP отвечает 422. Документ при
этом не возвращается.

В бандле нет сырых 32 байт ключа. Браузер хранит завёрнутый объект TPM,
IV, шифртекст и подпись квитанции. Открыть объект может только этот
модуль при том же измерении PCR.

Прежние JSON-маршруты на месте:

```text
GET  /v1/health
POST /v1/protect
POST /v1/open
```

В JSON можно передать `"cipher": "magma"` и `"mode": "cbc"`. Без полей
остаются Кузнечик и CTR. Файл документа принимается как
`multipart/form-data` на том же `/v1/protect`. `/v1/open` возвращает
байты документа: текст как UTF-8 или Windows-1251, картинку как есть.

```bash
curl -s -X POST http://127.0.0.1:8765/v1/protect \
  -H 'Content-Type: application/json' \
  -d '{"config":"service=personnel\nrecord=card\nversion=1\n","document":"карточка сотрудника","cipher":"magma"}'
```

Ответ содержит `bundle` и `journal`. В `bundle` есть `ciphertext`, IV,
завёрнутые `sealed_private` и `sealed_public`, подпись квитанции.
Поля с 32 байтами ключа нет. `ciphertext_url` отдаёт те же байты
шифртекста отдельным файлом. `/v1/open` с тем же `config` и этим
`bundle` возвращает документ. `version=2` даёт 403 и `"rc":"0x99d"`.
