# TPM Lab

Лаборатория встраивает отечественные шифры ГОСТ Р 34.12-2015, Кузнечик и Магму, в программный TPM и поднимает на нём сервис хранения документа. Ключ создаёт модуль. Наружу уходят шифртекст, завёрнутый объект и подпись квитанции. Открыть документ можно только при той же измеренной конфигурации.

`swtpm` здесь — процесс, который отвечает на команды TPM 2.0. Стенд не заявляет физическую защиту отдельного чипа.

[Образы](#образы-и-запуск) · [Схема сервиса](#схема-сервиса) · [Спринты](#как-шёл-проект) · [Снимки](#снимки-страницы) · [Карта](#карта-репозитория)

## Образы и запуск

Готового файла образа в git нет. Образ появляется локально после `docker build` из каталога репозитория. Имя образа — метка Docker, не путь в дереве файлов.

| Образ | Откуда собирается | Что внутри | Зачем |
| --- | --- | --- | --- |
| `tpm-lab-kuznyechik` | [`infra/libtpms/Dockerfile`](infra/libtpms/Dockerfile) | `libtpms` 0.10.1 с Кузнечиком и Магмой, `swtpm` 0.10.1, HTTP-страница | итоговый сервис, Sprint 05–06 |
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

Тот же сценарий JSON-ом. Без поля `cipher` остаётся Кузнечик, режим в обоих случаях CTR.

```bash
curl -s -X POST http://127.0.0.1:8765/v1/protect \
  -H 'Content-Type: application/json' \
  -d '{"config":"service=personnel\nrecord=card\nversion=1\n","document":"карточка сотрудника","cipher":"magma"}'
```

Хранилище на штатном `swtpm`, где Кузнечик считается в процессе:

```bash
docker build -t tpm-lab-pytss -f infra/docker-tpm/Dockerfile.pytss .
docker run --rm --entrypoint /lab/run-vault.sh tpm-lab-pytss
```

Подробности сборки Магмы и номера алгоритмов: [Магма и клиент модуля](docs/labs/magma-and-client.md).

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
  api -->|"бандл, журнал, файл шифртекста"| page
```

Закрытие документа. Ключ в ответе не появляется: `TPM2_Create` получает пустое секретное поле и возвращает завёрнутый объект.

```mermaid
sequenceDiagram
  participant B as Браузер
  participant A as vault_api
  participant T as swtpm и libtpms
  B->>A: закрыть, шифр и файлы
  A->>T: сброс и Extend PCR 16
  A->>T: TPM2_Create
  T-->>A: объект ключа
  A->>T: EncryptDecrypt2, режим CTR
  A->>T: TPM2_Sign квитанции
  A-->>B: бандл, журнал, ссылка на шифртекст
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

Quote и LUKS в эти спринты не входили. Полный план недель: [roadmap](docs/roadmap.md).

## Снимки страницы

Закрытие. Журнал показывает измерение PCR, создание ключа, шифрование и подпись.

![Закрытие документа](docs/labs/figures/sprint-06-protect.png)

Открытие тем же файлом конфигурации возвращает документ.

![Открытие документа](docs/labs/figures/sprint-06-open.png)

Другая конфигурация. Код TPM `0x99d` виден и в плашке, и в шаге `EncryptDecrypt2`.

![Отказ при другой конфигурации](docs/labs/figures/sprint-06-policy.png)

## Карта репозитория

| Куда | Что там |
| --- | --- |
| [`infra/libtpms/`](infra/libtpms/) | Dockerfile итогового образа, патчи Кузнечика и Магмы, профиль `swtpm` |
| [`src/tpm_lab/`](src/tpm_lab/) | HTTP-сервис, страница, кадры TPM, раннер |
| [`native/`](native/) | Блоки Кузнечика и Магмы на C |
| [`infra/docker-tpm/`](infra/docker-tpm/) | Образы `tpm-lab-pytss`, `tpm-lab-demo`, `tpm-lab-mssim` |
| [`infra/vm/`](infra/vm/) | Гость QEMU и virtual TPM |
| [`docs/sprints/`](docs/sprints/) | Отчёты Sprint 01–06 |
| [`docs/labs/`](docs/labs/) | Записки стендов и снимки страницы |
| [`docs/architecture.md`](docs/architecture.md) | Стек и граница доверия |
| [`docs/decisions/`](docs/decisions/) | Почему Apple Silicon, Linux VM и `swtpm` |

Отчёты: [01](docs/sprints/sprint-01.md) · [02](docs/sprints/sprint-02.md) · [03](docs/sprints/sprint-03.md) · [04](docs/sprints/sprint-04.md) · [05](docs/sprints/sprint-05.md) · [06](docs/sprints/sprint-06.md)
