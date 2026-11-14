# TPM Lab

Учебный командный проект по исследованию TPM 2.0 и механизмов hardware root of trust в виртуализированной среде.

## Проблема и учебная цель

TPM объединяет аппаратные концепции, протокол команд и несколько уровней software stack. Из-за этого начинающему трудно связать PCR, ключи, policy и sealing с наблюдаемым поведением системы. Проект должен дать воспроизводимую лабораторию, в которой два студента смогут поэтапно исследовать:

- обнаружение TPM и чтение capabilities;
- чтение и `Extend` регистров PCR;
- создание TPM-backed ключей, подпись и проверку;
- sealing секрета и привязку `Unseal` к PCR policy;
- различия уровней абстракции FAPI и ESAPI.

## Важная граница модели

Лаборатория планируется на реальном Mac с Apple Silicon, с реально исполняемыми Ubuntu ARM64, TPM2-TSS, `tpm2-tools` и будущими программами. Сам TPM 2.0 будет **эмулирован программой `swtpm`**. Это позволяет исследовать интерфейсы и поведение TPM, но **не моделирует физическую tamper resistance, side-channel resistance или стойкость отдельного TPM-чипа к физическим атакам**.

## Планируемая архитектура

```text
macOS Apple Silicon
  -> UTM / QEMU
    -> Ubuntu 24.04 ARM64
      -> TPM Lab Runner
        -> tpm2-tools / будущие FAPI и ESAPI программы
          -> TPM2-TSS
            -> TCTI
              -> swtpm (эмуляция TPM 2.0)
```

Подробности и границы доверия: [архитектура](docs/architecture.md).

## Текущий этап

Выполнены шесть спринтов. Целевой путь `Mac -> QEMU -> Ubuntu ARM64 -> /dev/tpmrm0 -> swtpm` поднят и прогнан тем же runner (10 PASS / 0 FAIL). Поверх сокетного стенда собрано хранилище: ключ Кузнечика запечатан к измерению конфигурации, документ шифруется снаружи TPM, те же шаги есть на ESAPI и FAPI, ESAPI-вариант доступен по HTTP (21 PASS / 0 FAIL). Quote и LUKS не реализованы. Отдельный образ `tpm-lab-kuznyechik` создаёт ключ внутри TPM и шифрует документ командой TPM в режиме CTR. В этом образе два локальных шифра: Кузнечик и Магма. Образ `tpm-lab-pytss` по-прежнему шифрует в процессе и Магму не содержит.

- **Sprint 01** — проектный baseline: charter, Architecture v0.1, ТЗ v0.1, backlog, DoD, risks и ADR по Apple Silicon / Linux VM / `swtpm`.
- **Sprint 02** — ARM64 Docker technical spike с software TPM `swtpm` и общий набор TPM-проверок (10 PASS / 0 FAIL).
- **Sprint 03** — тот же набор на Microsoft TPM 2.0 Reference Implementation (`ms-tpm-20-ref`) через TCTI `mssim` (снова 10 PASS / 0 FAIL).
- **Sprint 04** — QEMU ARM64 VM и virtual TPM (10 PASS / 0 FAIL через `/dev/tpmrm0`). Рядом ESAPI на сокете (10 PASS / 0 FAIL), сравнение ESAPI/FAPI на PCR-seal и Кузнечик с ключом в TPM (8 PASS / 0 FAIL).
- **Sprint 05** — хранилище документа. Образ `tpm-lab-pytss`: ключ запечатан к PCR 16, шифр в процессе, ESAPI, FAPI и HTTP (21 PASS / 0 FAIL). Образ `tpm-lab-kuznyechik`: ключ создаёт TPM, документ шифрует `EncryptDecrypt2` в режиме CTR (9 PASS / 0 FAIL).
- **Sprint 06** — Магма в том же `libtpms` и страница клиента криптомодуля. Образ `tpm-lab-pytss` по-прежнему шифрует в процессе.

Docker-стенды остаются исследовательскими. Демонстрации дальше идут из гостя.

## Sprint 06 — Магма и страница модуля

Кузнечик в образе `tpm-lab-kuznyechik` уже считается внутри `libtpms`. Sprint 06 добавляет второй шифр ГОСТ Р 34.12-2015, Магму, и страницу, с которой хранилище закрывается и открывается без ручного JSON.

Магма — сеть Фейстеля на 32 раунда. Блок 64 бита, ключ 256 бит. Подстановки и расписание раундов взяты из стандарта. Контрольный пример: открытый текст `fedcba9876543210`, шифртекст `4ee901e5c2d8ca3d`. Одна и та же функция есть в `src/tpm_lab/magma.py` и `native/magma.c`. В `libtpms` 0.10.1 она подключена локальным номером `0x0011`. Это свободное значение заголовка этой версии, между `NULL` (`0x0010`) и `SM3` (`0x0012`). Номер Кузнечика `0x0024` оставлен как был. В реестре TCG ни того, ни другого номера нет, системный `tpm2-tss` их не маршалит, поэтому кадры `Create`, `Load` и `EncryptDecrypt2` собраны байтами. Режимы те же, что у Кузнечика: CTR, OFB, CBC, CFB, ECB. Сервис пользуется CTR.

Ключ по-прежнему создаёт `TPM2_Create`: секретное поле пустое, 32 байта ключа в ответ не входят. Документ шифрует `EncryptDecrypt2`. Объект привязан к PCR 16. Та же конфигурация открывает документ. Другая конфигурация получает от TPM `0x99d`, HTTP отвечает 403. Изменённый байт шифртекста ломает квитанцию, HTTP отвечает 422.

Записка со сборкой и примером JSON: [Магма и клиент модуля](docs/labs/magma-and-client.md). Отчёт: [Sprint 06](docs/sprints/sprint-06.md).

### Сборка и проверки

Образ собирается из `infra/libtpms/Dockerfile`. Внутри клонируется `libtpms` 0.10.1, к нему применяются `apply_kuznyechik.py` и `apply_magma.py`, затем против этой библиотеки собирается `swtpm` 0.10.1. Готовый процесс поднимается профилем, в котором перечислены `kuznyechik` и `magma`. Без этой строки `GetCapability` локальный номер не показывает.

```bash
docker build -t tpm-lab-kuznyechik -f infra/libtpms/Dockerfile .
docker run --rm tpm-lab-kuznyechik
```

Раннер `src/tpm_lab/run_kuznyechik_inside.py` печатает две независимые сводки. Кузнечик остаётся 9 PASS / 0 FAIL. Магма отдельно проходит контрольный блок, круговой тест пяти режимов, создание ключа внутри TPM, открытие, чужую конфигурацию и порчу шифртекста: 11 PASS / 0 FAIL.

Страница клиента:

```bash
docker run --rm -p 8765:8765 --entrypoint python3 tpm-lab-kuznyechik -m tpm_lab.vault_api
```

Адрес: `http://127.0.0.1:8765/`.

На странице выбираются файл конфигурации, файл документа и шифр. «Закрыть» измеряет конфигурацию в PCR 16, создаёт ключ и шифрует документ. Журнал показывает команды TPM и коды ответов. Шифртекст скачивается отдельным файлом. «Открыть» берёт текущий файл конфигурации и бандл последнего закрытия. В бандле лежат завёрнутый объект TPM, IV, шифртекст и подпись квитанции. Сырого ключа там нет.

Тот же сценарий доступен прежним JSON:

```bash
curl -s -X POST http://127.0.0.1:8765/v1/protect \
  -H 'Content-Type: application/json' \
  -d '{"config":"service=personnel\nrecord=card\nversion=1\n","document":"карточка сотрудника","cipher":"magma"}'
```

Поле `cipher` принимает `kuznyechik` или `magma`. Если его нет, остаётся Кузнечик. Режим в обоих случаях CTR.

Маршруты, которые были в Sprint 05, на месте: `GET /v1/health`, `POST /v1/protect`, `POST /v1/open`. Файл документа можно передать как `multipart/form-data` на `/v1/protect`.

### Страница на стенде

Закрытие документа. В журнале видны измерение PCR, `TPM2_Create` без сырого ключа, `EncryptDecrypt2` и подпись квитанции.

![Закрытие документа Кузнечиком](docs/labs/figures/sprint-06-protect.png)

Открытие тем же файлом конфигурации возвращает исходный документ.

![Открытие документа](docs/labs/figures/sprint-06-open.png)

Другой файл конфигурации. TPM отклоняет `EncryptDecrypt2` кодом `0x99d`, страница показывает HTTP 403.

![Отказ при другой конфигурации](docs/labs/figures/sprint-06-policy.png)

## Current technical spike

Воспроизводимые ARM64 Docker laboratories:

- [ARM64 Docker + swtpm](docs/labs/docker-arm64-swtpm.md) — [runbook](docs/labs/docker-arm64-swtpm-runbook.md) — Sprint 02
- [ARM64 Docker + ms-tpm-20-ref](docs/labs/docker-arm64-mssim.md) — [runbook](docs/labs/docker-arm64-mssim-runbook.md) — Sprint 03
- [QEMU ARM64 + virtual TPM](docs/labs/qemu-arm64-vtpm.md) — [runbook](docs/labs/qemu-arm64-vtpm-runbook.md) — Sprint 04
- [ESAPI, FAPI и ключ Кузнечика](docs/labs/fapi-esapi-kuznyechik.md)
- [Хранилище с измерением конфигурации](docs/labs/measured-vault.md) — Sprint 05
- [Кузнечик внутри TPM](docs/labs/kuznyechik-inside-tpm.md) — образ `tpm-lab-kuznyechik`
- [Магма и клиент модуля](docs/labs/magma-and-client.md) — Sprint 06
- [Облачный vTPM](docs/research/cloud-vtpm.md)

Отчёты спринтов:

- [Sprint 01](docs/sprints/sprint-01.md)
- [Sprint 02](docs/sprints/sprint-02.md)
- [Sprint 03](docs/sprints/sprint-03.md)
- [Sprint 04](docs/sprints/sprint-04.md)
- [Sprint 05](docs/sprints/sprint-05.md)
- [Sprint 06](docs/sprints/sprint-06.md)

## План на 17 недель

- недели 1–6: charter, requirements, architecture, technical specification и воспроизводимый дизайн среды;
- недели 7–12: обязательные demo и интегрированный MVP;
- недели 13–17: FAPI/ESAPI, тестирование, стабилизация, документация и совместная защита.

Детальный план: [roadmap](docs/roadmap.md), [backlog](docs/backlog.md) и [demo roadmap](docs/demo-roadmap.md).

## Структура репозитория

```text
README.md                  — точка входа
docs/
  project-charter.md       — цели, scope и критерии успеха
  requirements.md          — функциональные и нефункциональные требования
  technical-specification.md — техническая спецификация v0.1
  architecture.md          — deployment, software stack и demo flow
  glossary.md              — краткий словарь терминов
  sprints/                 — еженедельные Sprint records
  demo-notes/              — сценарии и материалы защиты
  research/                — исследования simulator backends и сравнение с Handbook
  labs/                    — лабораторные стенды и runbook
infra/
  docker-tpm/              — ARM64 Docker + swtpm и ms-tpm-20-ref technical spikes
  vm/                      — QEMU ARM64 + swtpm, Sprint 04
  setup/                   — указатель на setup целевой среды
demos/                     — будущие автоматизированные демонстрации
src/                       — ESAPI, FAPI (tss2) и HTTP-хранилище
native/                    — Кузнечик и Магма на C, сверка с Python
tests/                     — будущие автоматические проверки
scripts/                   — будущие setup/reset/run scripts
```

Каталоги целевой VM/FAPI/ESAPI реализации содержат поясняющие README. Исполняемые Docker spikes Sprint 02 (`swtpm`) и Sprint 03 (`ms-tpm-20-ref`) находятся в `infra/docker-tpm/` и не являются финальным MVP.

## Как организуется еженедельная работа

Каждая из 17 недель — отдельный Sprint с явными Sprint Goal, задачами, владельцем и reviewer, acceptance criteria, фактически завершённой работой, demo evidence, рисками и планом следующего Sprint. Student A и Student B должны поочерёдно выполнять и проверять технические задачи; документация не закрепляется только за одним участником.

Процесс готовности описывает [Definition of Done](docs/definition-of-done.md), риски — [risk register](docs/risks.md), рекомендуемую доску — [GitHub Projects setup](docs/github-projects.md).

## Основные документы

- [Project Charter](docs/project-charter.md)
- [Requirements](docs/requirements.md)
- [Technical Specification v0.1](docs/technical-specification.md)
- [Architecture](docs/architecture.md)
- [Glossary](docs/glossary.md)
- [17-week Roadmap](docs/roadmap.md)
- [Backlog](docs/backlog.md)
- [Demo Roadmap](docs/demo-roadmap.md)
- [Definition of Done](docs/definition-of-done.md)
- [Risks](docs/risks.md)
- [GitHub Projects setup](docs/github-projects.md)
- [Sprint 01](docs/sprints/sprint-01.md)
- [Sprint 01 defense notes](docs/demo-notes/sprint-01-defense.md)
- [Sprint 02](docs/sprints/sprint-02.md)
- [Sprint 03](docs/sprints/sprint-03.md)
- [Sprint 04](docs/sprints/sprint-04.md)
- [Sprint 04 defense notes](docs/demo-notes/sprint-04-defense.md)
- [Sprint 05](docs/sprints/sprint-05.md)
- [Sprint 06](docs/sprints/sprint-06.md)
- [ADR-004: TPM simulator strategy](docs/decisions/ADR-004-simulator-strategy.md)
- [Исследование TPM simulators](docs/research/tpm-simulators-and-tooling.md)
- [Сравнение с TPM Handbook](docs/research/tpm-handbook-comparison.md)
- [ARM64 Docker + ms-tpm-20-ref](docs/labs/docker-arm64-mssim.md)
- [Дизайн runner](docs/labs/runner-design.md)
