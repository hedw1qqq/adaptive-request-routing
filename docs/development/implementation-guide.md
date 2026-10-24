# Руководство реализации

Главная передача: [HANDOFF_TO_SOL.md](../../HANDOFF_TO_SOL.md). Этот файл фиксирует практические ограничения, а не готовый код.

## Слои и зависимости

Routing зависит только от typed config, monotonic clock, RNG и state view; никакой HTTP/Prometheus/admin зависимости. Публичный routing.Balancer владеет lease lifecycle; Transport владеет HTTP attempt и отдаёт нормализованный Outcome в Complete. Accounting владеет token и pending list. Health adapter сериализует Complete+receipt processing и probe outcomes, вызывает SetAvailable; сама библиотека линейризует state transitions. Сетевые ожидания вне блокировок. Replica и runner не импортируются в policy.

Начальная реализация должна быть простой: один state mutex, immutable конфигурация на run, O(1) healthy pool updates, никакой premature lock-free схемы. Network I/O и disk writes вне state lock. Не заменять глобальную блокировку, пока overhead measurements не показывают проблему; изменение синхронизации требует новых concurrency tests и ADR.

## Go и HTTP

Использовать стандартную библиотеку, где достаточна. Выбор HTTP/Prometheus/YAML зависимостей обосновать и закрепить в T02. Контекст отмены должен доходить до worker и upstream. Response body дочитывать/закрывать в рамках deadline и limit; не оставлять connection leak. Встроенные transport retries необходимо проверить на реально выбранной версии и исключить согласно one-attempt contract, а не полагаться только на название POST.

Явные единицы durations и enum outcomes предпочтительнее строковых сравнений по error text. Floating scores ограничены finite values; negative Δ clock — invariant error. Никаких произвольных sleep в routing path. Default settings берутся из configuration contract и сериализуются в resolved config.

## Расширение policy

Добавить ID, config validation, formulas/documentation, state/update logic и общий suite boundary cases. Новая policy не меняет health/retries/workload. Для дополнительного источника информации создать отдельную experimental family и ADR. Смена названия прежней policy без смены semantics не нужна; смена формулы при том же ID требует version field/нового protocol.

## Данные и процессы

Go runner управляет Compose subprocess через argument arrays и проверяет exit codes. Окружение не содержит секретов в командной строке/manifest. Project name уникален для run; cleanup проверяет принадлежность. Перезапуск не перезаписывает предыдущие raw artifacts. Python только читает immutable raw и пишет derived outputs в отдельный каталог.

## Локальный процесс работы

Выбрать следующую готовую T-задачу; прочитать её документы; сделать небольшой reviewable change; выполнить checks; обновить task evidence/status; commit. Первый runnable CLI в README появляется только после проверки команды. Нельзя отмечать tests/experiments успешными по одному launch без конечного результата и артефактов.

Public signatures/types/errors/Close — [public-api](../architecture/public-api.md). Приоритетный порядок T03→T06→T05: public lifecycle сначала проверяется без HTTP. Peak metric чтение мутирует state только при выборе; Snapshot/logging не вызывают Get. Для H2 native float timing не округлять в целые ms, full-call сохранять отдельно. Default-only и β-only diff защищаются config tests.

На текущем Windows/WSL ПК batch runner исполнять с native Linux filesystem по [ADR0060](../adr/0060-monotonic-sdk-batch-source.md): копия committed runner в fresh local directory, SHA/size до/после и runtime-copy metadata в experiment-data. Исходный executable/build evidence сохранять; каждый run повторно проверяет actual executable bytes. Два `/mnt/c` attempts получили несуществующий `/Users/…` от os.Executable и сохранены invalid; не добавлять path-prefix fallback и не отключать guards. Raw по-прежнему хранятся локально в ignored experiment-data, не в Git; это не независимый backup.
