# TPM Lab

Лаборатория исследует TPM 2.0 в виртуальной среде: как модуль обнаруживается, как PCR меняется через `Extend`, как создаётся ключ, как снимается подпись и как `Unseal` зависит от policy. Рядом сравниваются ESAPI и FAPI. Путь стенда: Mac с Apple Silicon, гость Ubuntu ARM64, команды TPM до `swtpm`.

Дальше этот путь стал сервисом. В программный TPM встроены отечественные шифры ГОСТ Р 34.12-2015, Кузнечик и Магма. Сервис закрывает файл ключом, который создаёт модуль: текст, картинку или другой документ. Ключ за границу TPM не выходит. На странице выбирается режим CTR, OFB, CBC, CFB или ECB, виден шифртекст, а после открытия — сам документ. Текст читается как UTF-8 или Windows-1251. Открыть документ можно только при той же измеренной конфигурации. Закрытая копия — бандл: шифртекст, завёрнутый ключ и квитанция. Файл состояния `swtpm` по-прежнему читает владелец хоста: это процесс, не отдельный чип, и физическую защиту чипа стенд не заявляет.

[Образы](#образы-и-запуск) · [Схема сервиса](#схема-сервиса) · [Спринты](#как-шёл-проект) · [Снимки](#снимки-страницы) · [Карта](#карта-репозитория)

<img width="1177" height="853" alt="Снимок экрана 2026-12-25 в 17 50 36" src="https://github.com/user-attachments/assets/3d7e792a-e4bb-432d-a1a8-f9ded08cc0d8" />


## Образы и запуск

Готового файла образа в git нет. Образ появляется локально после `docker build` из каталога репозитория. Имя образа — метка Docker, не путь в дереве файлов.

| Образ | Откуда собирается | Что внутри | Зачем |
| --- | --- | --- | --- |
| `tpm-lab-kuznyechik` | [`infra/libtpms/Dockerfile`](infra/libtpms/Dockerfile) | `libtpms` 0.10.1 с Кузнечиком и Магмой, `swtpm` 0.10.1, HTTP-страница | итоговый сервис, Sprint 05–07 |
| `tpm-lab-pytss` | [`infra/docker-tpm/Dockerfile.pytss`](infra/docker-tpm/Dockerfile.pytss) | штатный `swtpm`, шифр в процессе, ESAPI, FAPI, HTTP | хранилище Sprint 04–05, без Магмы |
| `tpm-lab-demo` | [`infra/docker-tpm/Dockerfile`](infra/docker-tpm/Dockerfile) | `swtpm` и общий runner | Sprint 02 |
| `tpm-lab-mssim` | [`infra/docker-tpm/Dockerfile.mssim`](infra/docker-tpm/Dockerfile.mssim) | Microsoft TPM 2.0 Reference | Sprint 03 |

Итоговый сервис — первый образ. Сборка и проверка:

```bash
docker build -t tpm-lab-kuznyechik -f infra/libtpms/Dockerfile .
docker run --rm tpm-lab-kuznyechik
```

Ожидаемый итог раннера: `KUZNYECHIK INSIDE TPM: PASS` (9 PASS / 0 FAIL) и отдельно `MAGMA INSIDE TPM: PASS` (11 PASS / 0 FAIL).

Страница клиента на порту 8765:

```bash
docker run --rm -p 8765:8765 --entrypoint python3 tpm-lab-kuznyechik -m tpm_lab.vault_api
```

Адрес: `http://127.0.0.1:8765/`.

Тот же сценарий JSON-ом. Без поля `cipher` остаётся Кузнечик, без поля `mode` остаётся CTR. Режим можно выбрать: `ctr`, `ofb`, `cbc`, `cfb`, `ecb`. Открытие читает режим из бандла. CBC и ECB дополняют последний блок. Примеры файлов для страницы лежат в `demos/samples/` и отдаются с того же порта по `/samples/`.

```bash
curl -s -X POST http://127.0.0.1:8765/v1/protect \
  -H 'Content-Type: application/json' \
  -d '{"config":"service=personnel\nrecord=card\nversion=1\n","document":"карточка сотрудника","cipher":"magma","mode":"cbc"}'
```

Хранилище на штатном `swtpm`, где Кузнечик считается в процессе:

```bash
docker build -t tpm-lab-pytss -f infra/docker-tpm/Dockerfile.pytss .
docker run --rm --entrypoint /lab/run-vault.sh tpm-lab-pytss
```

Подробности сборки Магмы и номера алгоритмов: [Магма и клиент модуля](docs/labs/magma-and-client.md). Текущая страница, режимы и вердикт: [Страница итогового сервиса](docs/labs/client-page.md).

## Схема сервиса

Страница и `vault_api` живут в одном контейнере `tpm-lab-kuznyechik`. Рядом в том же контейнере слушает `swtpm`. Блок Кузнечика и блок Магмы лежат внутри `libtpms`, не в процессе Python.

```mermaid
flowchart LR
  page["Страница<br/>браузер :8765"]
  api["vault_api<br/>Python"]
  swtpm["swtpm<br/>сокет :2321"]
  lib["libtpms 0.10.1"]
  kuz["Кузнечик<br/>0x0024"]
  mag["Магма<br/>0x0011"]

  page -->|"конфигурация и документ"| api
  api -->|"PCR 16, Create, EncryptDecrypt2, Sign"| swtpm
  swtpm --> lib
  lib --> kuz
  lib --> mag
  api -->|"шифртекст, журнал, квитанция"| page
```

Закрытие документа. `TPM2_Create` получает пустое секретное поле. Ответ TPM на эту команду — успех. Ключ остаётся в модуле и в браузер не передаётся.

```mermaid
sequenceDiagram
  participant B as Браузер
  participant A as vault_api
  participant T as swtpm и libtpms
  B->>A: закрыть, шифр и файлы
  A->>T: сброс и Extend PCR 16
  A->>T: TPM2_Create, секретное поле пустое
  T-->>A: успех, ключ остаётся в TPM
  A->>T: EncryptDecrypt2, выбранный режим
  A->>T: TPM2_Sign квитанции
  A-->>B: шифртекст, журнал, подпись квитанции
```

Открытие идёт тем же путём в обратную сторону: снова PCR 16, затем `EncryptDecrypt2` и проверка квитанции. Другая конфигурация останавливается на политике PCR, код TPM `0x99d`, HTTP 403. Подмена байта шифртекста ломает квитанцию, HTTP 422.

Номера `0x0024` и `0x0011` локальные для этой сборки `libtpms`. В реестре TCG их нет, поэтому кадры команд собраны байтами, а имя в `tpm2_getcap` не печатается. `GetCapability` номера возвращает, потому что профиль `swtpm` перечисляет `kuznyechik` и `magma`.

## Как шёл проект

| Спринт | Что добавилось | Проверка | Запись |
| --- | --- | --- | --- |
| 01 | Границы стенда, требования, архитектура, выбор `swtpm` | документы | [отчёт](docs/sprints/sprint-01.md) |
| 02 | Docker ARM64 и общий runner на `swtpm` | 10 PASS | [стенд](docs/labs/docker-arm64-swtpm.md) |
| 03 | Тот же runner на Microsoft TPM 2.0 Reference | 10 PASS | [стенд](docs/labs/docker-arm64-mssim.md) |
| 04 | Гость QEMU, `/dev/tpmrm0`, ESAPI, FAPI, ключ Кузнечика снаружи TPM | 10, 10 и 8 PASS | [ВМ](docs/labs/qemu-arm64-vtpm.md) |
| 05 | Хранилище: PCR 16, печать квитанции, HTTP. Отдельный образ шифрует Кузнечиком внутри TPM | 21 и 9 PASS | [хранилище](docs/labs/measured-vault.md) |
| 06 | Магма рядом с Кузнечиком, страница, файл документа, журнал команд | 9 и 11 PASS | [Магма](docs/labs/magma-and-client.md) |
| 07 | Любой файл, русский текст, режимы шифрования, шифртекст на экране, вердикт | 9 и 11 PASS | [страница](docs/labs/client-page.md) |

Quote и LUKS в эти спринты не входили. Полный план недель: [roadmap](docs/roadmap.md).

## Страница

Текущий клиент описан в [записке](docs/labs/client-page.md). На странице выбираются конфигурация, документ, шифр и режим. После закрытия видны шифртекст, вердикт и журнал команд. После открытия виден документ: текст или картинка. Снимки предыдущей страницы, с фиксированным CTR, лежат в [записке Sprint 06](docs/labs/magma-and-client.md).

## Карта репозитория

| Куда | Что там |
| --- | --- |
| [`infra/libtpms/`](infra/libtpms/) | Dockerfile итогового образа, патчи Кузнечика и Магмы, профиль `swtpm` |
| [`src/tpm_lab/`](src/tpm_lab/) | HTTP-сервис, страница, кадры TPM, раннер |
| [`native/`](native/) | Блоки Кузнечика и Магмы на C |
| [`infra/docker-tpm/`](infra/docker-tpm/) | Образы `tpm-lab-pytss`, `tpm-lab-demo`, `tpm-lab-mssim` |
| [`infra/vm/`](infra/vm/) | Гость QEMU и virtual TPM |
| [`docs/sprints/`](docs/sprints/) | Отчёты Sprint 01–07 |
| [`docs/labs/`](docs/labs/) | Записки стендов и снимки страницы |
| [`docs/architecture.md`](docs/architecture.md) | Стек и граница доверия |
| [`docs/roadmap.md`](docs/roadmap.md) | Фактический ход спринтов 01–07 |
| [`docs/decisions/`](docs/decisions/) | Почему Apple Silicon, Linux VM и `swtpm` |

Отчёты: [01](docs/sprints/sprint-01.md) · [02](docs/sprints/sprint-02.md) · [03](docs/sprints/sprint-03.md) · [04](docs/sprints/sprint-04.md) · [05](docs/sprints/sprint-05.md) · [06](docs/sprints/sprint-06.md) · [07](docs/sprints/sprint-07.md)
