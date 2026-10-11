# Компоненты и ответственность

| Компонент / будущий каталог | Делает | Не должен делать | Проверка |
|---|---|---|---|
| `cmd/router`, `internal/router` | HTTP validation, deadline, единственная upstream attempt, ответ | Принимать решения из server queue/admin state | Contract/integration tests |
| `routing` (public package) | Public Balancer, deterministic выбор, estimator state, lease lifecycle | Сеть, диск, Prometheus queries, запуск goroutine на выбор | Табличные/state tests |
| accounting внутри `routing` | Reserve/Complete, in-flight, oldest pending, tokens | Терять завершение при ошибке/отмене | Race/stress/invariant tests |
| `internal/health` | UP/DOWN, active probes, cooldown, epochs | Использовать latency для индивидуальной health policy | Failure timeline tests |
| `cmd/replica`, `internal/replica` | Workers/FIFO, workload, cancellation, telemetry | Подсказывать policy будущую производительность | Queue/resource tests |
| `cmd/experiment`, `internal/experiment` | Config validation, Compose lifecycle, k6, timeline, artifact sealing | Самостоятельно менять параметры до получения нужного эффекта | Dry-run, interrupted-run tests |
| `load/` | k6 arrival scenarios, client events | Повторы, sleep между итерациями, adaptive rate по latency | Rate/accounting checks |
| `analysis/` | Проверка схем, CI, таблицы и графики из immutable raw | Удалять outliers без зарегистрированного правила | Known-fixture tests |
| `observability/` | Scrape config, dashboard definitions | Влиять на решение policy | Observer-effect checks |

Таблица задаёт обязанности модулей. Реализованные компоненты и незавершённые части runner/analysis перечислены в [PROJECT_STATUS.md](../../PROJECT_STATUS.md); проектируемый объём не означает завершённую реализацию.

## Общие ограничения ресурсов

Router ограничивает общее число зарезервированных запросов значением 4096. При достижении — 503 router_overload, без очереди в policy. Такой исход учитывается как ошибка и SLO violation, не как отказ реплики. Размер запроса до 4 KiB, ответа до 4 KiB; основной успешный payload фиксирован 256 байт. Keep-alive включён, HTTP/2 для основного профиля отключён. Transport не создаёт меньший скрытый лимит concurrency, чем заданный admission cap; все pool limits записываются.

Одна разделяемая transport-конфигурация для всех политик; каждый upstream имеет повторно используемые соединения. POST не должен автоматически повторяться: физическое число upstream attempts проверяется тестами и счётчиком, включая ошибки reused connection.

## Состояние

Один mutex защищает короткие изменения routing/accounting/health state. Сеть, логирование и сериализация выполняются вне него. Healthy pool — массив доступных ID и обратные индексы, удаление/добавление O(1), перестройка не делается на каждый запрос. RR хранит позицию по текущему массиву; fairness через изменение membership не обещается.

На реплику: n_i, UP/DOWN, epoch, список pending tokens в порядке reservation, EWMA state выбранной политики, failure count. Для oldest pending используется двусвязный список; token хранит ссылку на свой узел, Complete удаляет за O(1), oldest — голова. Общий accounting включён у всех методов, даже когда age не участвует в score. Policy state сбрасывается на новый процесс; при recovery — согласно [algorithms.md](algorithms.md).

## Runner lifecycle

Validate → prepare fresh run directory → start → wait readiness → warmup → measurement/timeline → stop arrivals → drain → collect → validate → seal. Ошибка на любом шаге сохраняет partial artifacts и status=invalid/aborted; повтор получает новый run_id. Cleanup касается только Compose project name данного run_id и его временных ресурсов, не чужих контейнеров.

Публичные типы и операции — [public-api.md](public-api.md). HTTP adapter хранит адреса/status/request_id; библиотека получает ReplicaID и typed Outcome. Health adapter — единственный writer SetAvailable в стенде; сериализует Complete+обработку receipt и результаты probes, сетевые ожидания вне блокировки. Epoch probe захватывается до отправки; ответ из старого epoch игнорируется. Короткий интервал Complete→SetAvailable допускается как свойство общего адаптера, одинакового для всех методов; Pick не ждёт сетевого probe.
