# Дорожная карта TPM Lab

Исходный план делил работу на 17 недельных спринтов: сначала документы, потом демо команд TPM, потом FAPI и ESAPI. На практике спринт стал длиннее недели, а номера разъехались с календарём. Discovery, PCR, ключ, подпись и seal вошли в спринты 02–05, а не в отдельные недели 07–11.

Ниже ход шести выполненных спринтов. Недельная сетка 07–17 как расписание больше не используется.

TPM по-прежнему программный: Ubuntu ARM64 в QEMU на Apple Silicon, команды идут в `swtpm`. Физическую защиту отдельного чипа стенд не заявляет.

## Выполненные спринты

### Sprint 01 — границы и документы

Зафиксированы цель, scope, Architecture v0.1, требования, ТЗ v0.1, backlog, критерии готовности, риски и решения по Apple Silicon, гостевому Linux и `swtpm`. Команд TPM в этом спринте нет.

Отчёт: [Sprint 01](sprints/sprint-01.md).

### Sprint 02 — Docker ARM64 и `swtpm`

Поднят контейнер Ubuntu ARM64 со `swtpm`, `tpm2-tools` и общим runner. Проверка: 10 PASS / 0 FAIL. Рядом собран обзор симуляторов.

Образ: `tpm-lab-demo` из [`infra/docker-tpm/Dockerfile`](../infra/docker-tpm/Dockerfile). Записка: [стенд](labs/docker-arm64-swtpm.md). Отчёт: [Sprint 02](sprints/sprint-02.md).

### Sprint 03 — второй симулятор

Тот же runner прогнан на Microsoft TPM 2.0 Reference через TCTI `mssim`. Снова 10 PASS / 0 FAIL. Основным симулятором проекта остаётся `swtpm`.

Образ: `tpm-lab-mssim` из [`infra/docker-tpm/Dockerfile.mssim`](../infra/docker-tpm/Dockerfile.mssim). Записка: [стенд](labs/docker-arm64-mssim.md). Отчёт: [Sprint 03](sprints/sprint-03.md).

### Sprint 04 — гость QEMU и уровни API

Ubuntu 24.04 ARM64 загружена в QEMU `virt`. Virtual TPM подключён как `tpm-tis-device` к host `swtpm`. Runner в госте через `/dev/tpmrm0`: 10 PASS / 0 FAIL.

На сокете отдельно прогнаны ESAPI (10 PASS), сравнение ESAPI и FAPI на PCR-seal и Кузнечик, у которого ключ хранит TPM, а блок считает процесс (8 PASS).

Записки: [ВМ](labs/qemu-arm64-vtpm.md), [ESAPI и FAPI](labs/fapi-esapi-kuznyechik.md). Отчёт: [Sprint 04](sprints/sprint-04.md).

### Sprint 05 — хранилище документа

Конфигурация измеряется в PCR 16. Квитанцию «этот шифртекст снят при такой конфигурации» подписывает TPM.

Два образа:

* `tpm-lab-pytss` — ключ Кузнечика запечатан к PCR, документ шифрует процесс. Те же шаги есть на ESAPI, FAPI и HTTP. 21 PASS / 0 FAIL.
* `tpm-lab-kuznyechik` — ключ создаёт TPM и наружу не отдаёт, документ шифрует `EncryptDecrypt2` в режиме CTR. 9 PASS / 0 FAIL.

Записки: [хранилище](labs/measured-vault.md), [Кузнечик внутри TPM](labs/kuznyechik-inside-tpm.md). Отчёт: [Sprint 05](sprints/sprint-05.md).

### Sprint 06 — Магма и страница клиента

В тот же `libtpms` 0.10.1 рядом с Кузнечиком добавлена Магма, ГОСТ Р 34.12-2015, блок 64 бита, ключ 256 бит. Локальный номер `0x0011` свободен в заголовке этой версии и не равен `0x0024`. В реестре TCG его нет. Режимы: CTR, OFB, CBC, CFB, ECB. Профиль `swtpm` перечисляет `magma`.

Раннер по-прежнему даёт Кузнечик 9 PASS и отдельно Магму 11 PASS. HTTP принимает файл документа, отдаёт шифртекст файлом и журнал команд. Страница на том же порту работает как клиент модуля. Ключ за границу TPM не выходит.

Образ `tpm-lab-pytss` Магму не содержит: там шифр по-прежнему считается в процессе.

Записка: [Магма и клиент](labs/magma-and-client.md). Отчёт: [Sprint 06](sprints/sprint-06.md).

## Что из исходного плана уже закрыто

| Тема исходного календаря | Где она фактически сделана |
| --- | --- |
| Discovery, capabilities | Runner Sprint 02, 03 и гость Sprint 04 |
| PCR Read и Extend | Тот же runner и хранилище Sprint 05 |
| Создание ключа, подпись | ESAPI и FAPI, Sprint 04–05 |
| Seal и policy PCR | Хранилище, чужая конфигурация даёт `0x99d` |
| FAPI и ESAPI | Sprint 04–05, один сценарий на двух уровнях |
| Отечественный шифр внутри TPM | Кузнечик в Sprint 05, Магма в Sprint 06 |

## Что остаётся

* Quote и LUKS не реализованы.
* Одна облачная VM с vTPM, без своего шифра внутри облачного TPM. Запись: [облачный vTPM](research/cloud-vtpm.md).
* Гость QEMU и сокетный HTTP-сервис пока не сведены в один прогон: страница ходит в `swtpm` контейнера, не в `/dev/tpmrm0`.
