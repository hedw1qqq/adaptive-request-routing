# Контракты schema1 / protocol2

T12 добавил `health-event`: отдельный stream availability transitions с event_type=health_transition и process-local offset. Router-event enum дополнен internal_error для invalid accounting runs; см. ADR0004. T13 добавил internal resolved `load-plan` (теперь20 schemas), safe integer/uint64 seed string/fixed VU checks. Первоначальные18 schemas T02 остаются историческим milestone.

Ревью T14 добавило `plan-registration` и `e09-pilot-selection` — теперь22 schemas. Они фиксируют final E09 rates/phases и структуру provenance по ADR0007. Go LoadRegistration дополнительно проверяет filesystem/hash/escape; schema validation не доказывает существование evidence или научную корректность pilot selection. `registration-synthetic.json` — исключительно contract fixture, не настоящий protocol freeze.

JSON Schema Draft 2020-12 в `v1/`; YAML resolved config валидируется после strict parsing в тот же data model. Все поля config обязательны, policy-поля зависят от algorithm, неприменимые/unknown keys отклоняются. `routing-config` — сериализованная спецификация Go Config, не JSON wire API библиотеки; его поля в ms преобразуются адаптером в time.Duration. Stable error IDs и attempted/outcome правила закреплены отдельно.

Проверены команды из корня (Python≥3.10):

```text
python -m pip install -r requirements/schema.lock
python -m unittest discover -s tests -p test_contracts.py
python scripts/validate_contracts.py config tests/fixtures/contracts/config-valid.json
```

Validator проверяет и schema, и межполе́вые инварианты: unique IDs, endpoint/count, ordered event times, equal fixed VUs, deadline ordering, variant coefficients, scales, native conversion и full-call alias. JSON/YAML duplicate keys и nonfinite values запрещены. Manifest/checksum completeness выполняет будущий T15; schema validation сама по себе не доказывает valid run.

Go loader T14 использует embedded schemas офлайн (`schemas/validate.go`), без Python subprocess. YAML anchors/aliases/merges/nonstring keys запрещены обоими loader. Config arrival fields start_rate_rps и stages.transition добавлены совместимо; resolved output сохраняет их явно. Runtime дополнительно требует представимость durations, целые ms для k6 и offsets событий внутри measurement. Семантика и boundaries — [ADR0009](../docs/adr/0009-config-load-resolution.md), [проверка](../docs/development/t14-config-verification.md).

`job-resolution` — strict wrapper для canonical Config/load-plan/Job/PlanBinding и template SHA, сохраняет provenance и обязательные research_results=false/h2_eligible=false. Config optional initial_states нормализуется в полный ordered healthy список; заданный список должен точно соответствовать endpoints. Go и Python разрешают ссылки между embedded/versioned schemas офлайн. Cross-field validator проверяет profile/seeds/durations/E09 binding. [ADR0010](../docs/adr/0010-canonical-job-resolution.md), [проверка72fixtures](../docs/development/t14-job-verification.md).

Все timestamps/elapsed/artifact intervals — integer ns; score и estimator — float seconds; исходный native HTTP duration — float ms. Nullable stage/timing поля означают отсутствие измерения, не ноль. `schema_version=1`, `protocol_version=2` обязательны у raw records и manifest; HTTP/admin имеют свои v1 contracts. Timestamp UTC — строка; runtime дополнительно проверяет формат/clock bounds при записи.

`timeline` уточнена по [ADR0011](../docs/adr/0011-control-timeline.md) до первого real writer; всего23schemas. Phase/action/attempted/origin и nullable anchor uncertainty/report/failure обязательны. Applied требует ACK и ordered host bounds; failed не может утверждать application time; not attempted имеет null sent/ack. Go TimelineEvent.Validate и Python validate_document проверяют межполевые инварианты и RFC3339 UTC≤9fraction digits. Server UTC не сравнивается с host UTC. [Go→Python76synthetic rows](../docs/development/t14-control-verification.md) проверяются в CI; это не precision evidence.

`producer-anchor`/`producer-binding` добавлены по [ADR0013](../docs/adr/0013-producer-clock-binding.md), теперь25schemas. Actual k6 source и три host/source probes позволяют пересчитать conditional interval; exact IDs/order/echo/ns limits проверяются. Passive marker допустим для raw, но Bind требует всех3owned probes. Binding v1 фиксирует clock_error_bound_ns=null и H1/H2=false: схему нельзя использовать для фиктивного прохождения precision gate. Native k6 и Go→Python fixtures проверяют protocol, не absolute accuracy.

`replica-lifecycle` добавлена по [ADR0014](../docs/adr/0014-replica-boot-observation.md), всего26schemas. Replica-event schema1 допускает optional pair boot_id/terminal_sequence для чтения legacy fixtures; новые runtime streams требуют эту пару и matching boot marker. Lifecycle counters обязательны, boot counters/offset=0. Relational validator проверяет UTC origin и stage durations/nulls; stream auditor проверяет boots, unique requests/sequences и shutdown count. Missing shutdown даёт unknown tail и physical_complete=false, не нулевые потери. [Docker evidence](../docs/development/t14-boot-verification.md) не закрывает scientific E06b/precision gates.

`tests/fixtures/contracts/*` — **synthetic_test_fixture**. Пример C_ref=1000, VU/CPU sets и любые времена проверяют только контракт, не являются калибровкой/рекомендацией оборудования. В resolved experiment config эти числа заменяются подтверждёнными pilot/calibration значениями. Runtime configs без калибровки не объявляются confirmatory-ready.

Defaults policy: RR/Random/LIF/P2C-LIF без estimator; EWMA τ2000/prior10/min.001ms/ε.02; Peak τ5000ms/ε.02/β0 (with_age β.5); DAE fast500/slow5000/prior10/min.001ms/ε.02/β.5; no_age β0; single slow500; no_explore ε0. Default path заполняется явным constructor и сохраняется в resolved-config; validator не подставляет значения молча.

Matrix series IDs S1/S2/S3/S4a/S4b/S4c/S5a/S5b/S6/S7, E10 и отдельные functional/pilot/calibration/reproduction присутствуют в manifest schema; перечень сценариев E01–E11b включает отдельные E05/E06 variants. Counts/budget проверяются будущим runner plan, не schema.

Проверенные версии в [toolchain.lock.json](../toolchain.lock.json). Версии k6/Prometheus/Grafana подтверждены release API; official image RepoDigests закреплены в infra/images.lock.json, actual functional Compose/T14 проверяет runtime и raw schemas. Это не подтверждает готовность scientific runner/resource/precision gates. Системная Windows/WSL toolchain не заменяется глобально; Go1.27.2 установлен из проверенного архива/Go toolchain download.

Native-execution — 27-я schema по ADR0017: native_functional_execution receipt, completed/invalid/aborted, science/precision/physical/resource flags=false. Completed означает process/control/artifact lifecycle, не полный measurement window или T15 seal. Go embedded validator не используется для этого receipt; Python independent API/CLI checker проверяет schema/hash/raw equivalence. Partial failures сохраняются.

ADR0055 добавляет отдельные native-monotonic-execution / compose-monotonic-execution schemas. kind и clock_source обязательны, legacy receipt schemas их отвергают; functional/source/resource/science flags не повышаются. Это отдельные strict contracts для explicit SDK runner, а не разрешение scientific seal. Проверяются Python cross-language audit и API/CLI/SIGINT fixtures.

ADR0056: producer-monotonic-reference — strict metadata contract существующего Go reference (kind/source/path/size/SHA/descriptor/base/Go/reported custom module), без binary/source attestation и external IO при offline validation. General readers и canonical projection различают SDK/legacy; UNKNOWN source и precision остаются blockers.
