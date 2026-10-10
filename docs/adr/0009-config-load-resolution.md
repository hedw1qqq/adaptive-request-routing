# ADR 0009 — строгая конфигурация и семантика поступлений

10.10.2026. Принято для следующего этапа T14. HTTP/public routing v1 и protocol 2 не меняются. Это подготовка входов runner, а не разрешение на scientific runs.

## Контракт

`experiment validate --config <json|yaml>` проверяет конфигурацию без Docker. `experiment resolve --config <path> --run-id <id> --endpoint <origin/v1/work> --warmup-seconds <n> --drain-seconds <n>` выводит resolved config и load-plan без запуска. Config описывает только measurement; warmup добавляется перед ним по methodology: первые30s при round(.3×C_ref) requests/s, затем оставшиеся60/150s при начальной measurement rate. Round использует ближайшее целое с ties вверх; actual integer connection rate сохраняется в load-plan. При preliminary warmup<30s сокращается только первая фаза; warmup0 пропускает её. Registered90/180 проверяется отдельно. Loader не округляет указанные measurement rates. Индекс запросов непрерывен, measurement_start_offset_ms отсчитывается от начала генератора; это проектная граница, фактический t0 и межпроцессная неопределённость будут измеряться runtime.

В config v1 добавляются **необязательные совместимые** `arrivals.start_rate_rps` и `arrivals.stages[].transition` (`hold|ramp`). Для прежнего steady config отсутствие start означает rate первой стадии, отсутствие transition означает hold. Resolved config всегда содержит оба поля явно. Hold устанавливает rate в начале стадии и держит её duration_s; ramp линейно изменяет предыдущую rate до rate_rps за duration_s. E02 требует явных start и ramp. Скачки E03/E08 преобразуются в нулевые k6 stages, а hold — в положительные constant stages. Семантика не выводится из имени сценария и не подменяется автоматически. Rates — целые requests/s ≤10^9, durations и client deadlines должны точно выражаться в миллисекундах для pinned k6. Округление αC_ref выполняет будущий resolver canonical jobs и сохраняет результат, текущий loader числа не округляет.

## Модули и данные

Сама добавка полей совместима с прежними steady fixtures. Ограничения integer rates/числа stages и представимости времени строже прежней schema-only проверки: ранее исполняемого loader не было. Такие неподдерживаемые k6 входы теперь отклоняются, а не округляются молча. Это уточнение executable config v1; HTTP/public routing contracts не затронуты, научных runs под прежней семантикой не было.

- `schemas`: embedding существующих JSON Schema, validation без сети. Go validator `github.com/santhosh-tekuri/jsonschema/v6@v6.0.3`, YAML `gopkg.in/yaml.v3@v3.0.1`; dependencies принадлежат экспериментальной инфраструктуре, пакет routing остаётся stdlib-only.
- `internal/experiment`: typed Config, bounded loader (1 MiB, depth64), строгие JSON/YAML keys, schema и cross-field checks, преобразование policy/workload в существующие Go validation contracts, построение load-plan.
- `cmd/experiment`: validate/resolve subcommands; read-only, stdout output, errors before runtime. Планировщик registered/budget сохраняется.
- Python contract validator использует ту же schema и семантику; parity fixtures проверяются в CI. YAML anchors, aliases, merges, nonstring mapping keys, multiple documents запрещены: resolved inputs должны быть явными.

## Риски и проверки

Duplicate/null/case/unknown keys и uint64 loss → отрицательные JSON/YAML tests, exact uint64 boundary. Расхождение hold/ramp → E02/E03/E08 area/timeline tests и schema validation emitted load-plan. Overflow/precision → bounds/duration tests, без implicit rounding. Настройки DAE/no_age → существующий routing.Config.Validate, никаких policy defaults поверх указанных чисел. Полный CLI smoke и общие Go/vet/race/schema checks до commit.

## Последовательность

1. Failing loader/CLI/load timeline tests.
2. Additive schema + Python parity, embedded validator и typed loader.
3. Pure load-plan resolution и CLI; проверить synthetic fixtures.
4. Документировать evidence и оставить T14 открытой.

Следующий этап отдельно связывает canonical Job с калиброванным C_ref/VU, исходными состояниями E04/E07 до warmup, fault timeline, owned Compose lifecycle и фактическими barriers. Текущая валидация не подтверждает происхождение C_ref, пригодность ресурсов, freeze или H2 precision; `research_results=false` в выводе resolver.
