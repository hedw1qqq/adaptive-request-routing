# Генератор protocol2

`workload.mjs` — один локальный k6 scenario, external arrivals, один POST/iteration, без redirects/retries/sleep в script. Pure core обеспечивает stateless class/index и оба client timings; используется `BigInt` для uint64 seed и SplitMix64. Work indices и ns offsets должны помещаться в JS safe integer. Полный config YAML разрешит runner T14; отдельный strict load-plan сохраняется в артефактах по schema1.

Самостоятельный functional fixture (не calibration): сначала router+replica с run-id `synthetic_test_fixture`; endpoint/response_bytes должны совпасть с `functional-plan.json`.

```text
k6 run --quiet --no-usage-report --new-machine-readable-summary=false --log-format=json --log-output=stdout --env ARR_LOAD_PLAN=./load/functional-plan.json load/workload.mjs
k6 run --quiet --no-usage-report --summary-mode disabled load/selftest.mjs
python tests/generator_check.py --k6 <k6-v2.3.0-binary> --output tmp
```

Сохранить stdout целиком: один JSON log record source=console/msg=`ARR_ANCHOR <JSON>` в первой iteration, terminal records msg=`ARR_EVENT <JSON>`, затем plain `ARR_SUMMARY <JSON>`. Anchor сохраняет actual scenario.startTime и Date.now, не время получения stdout. Не трактовать k6 progress/warnings как events. Summary использует legacy handleSummary contract, поэтому флаг false явный; новая summary shape отклоняется, не подменяется нулевыми counters. Runner проверяет exit, counts, unique IDs, original log и buffer losses. Ctrl-C/interrupted iterations не объявляются валидным run.

Опциональный `ARR_CLOCK_ENDPOINT=http://<private-runner-host>:<port>/clock/v1/probe` включает три однократных probes в setup до workload. Exact ACK обязателен; ошибка setup останавливает запуск без data attempts. Эти запросы идут в runner, не router/replica, и не входят в arr_started/arr_terminal; http_reqs включает дополнительные control probes. Без endpoint marker passive с clock_probes=[]; Go Bind такой marker не принимает. [ADR0013](../docs/adr/0013-producer-clock-binding.md) описывает projection и схемы. Узкий conditional interval не подтверждает accuracy/H1/H2. Native test проверяет protocol; scientific Docker producer/listener integration ещё требуется.

Start rate задаёт rate в начале; positive duration stage линейно ведёт к target. Для hold target равен текущему rate, для скачка вставить duration_ms=0 перед hold. Один scenario содержит все фазы, поэтому index_offset=0 не сбрасывается после warmup. Фактическая принадлежность фазе определяется send offset; временная привязка к router/replica требуется T14. Planned count — floor интеграла; endpoint arrival boundary discrepancy учитывается отдельно.

По [ADR0050](../docs/adr/0050-generator-end-guard.md) runtime options добавляют zero-rate tail G=min(1000ms,graceful_stop_ms−client_deadline_ms), если G>0: instant target0 и hold G. Runtime gracefulStop уменьшается на G; logical load-plan, положительный интеграл и общий бюджет T+drain не меняются. Это запас для dispatch последних logical arrivals, а не новые arrivals или увеличение допуска потерь. Actual send после logical end остаётся в global counters и drain, но вне measurement send-cohort; timestamps не сдвигаются. При slack0 mapping прежний, qualification не обещается.

При observation failure дополнительный error log `generator observation diagnostic <JSON>` сохраняет request/work index, before/after/scenario-start Unix ms и reason. Это не ARR_EVENT, не terminal и не исправление часов; следующий exec.test.fail и nonzero exit сохраняют invalid статус. Исходный error stream обязателен даже при наличии ARR_SUMMARY.

Тестовый helper запускает только bounded localhost endpoints и собственный k6 process: success, invalid payload, queue full, redirect, connection reset, deadline, VU exhaustion и stdout backpressure. Данные synthetic_test_fixture и research_results=false. На локальной WSL без pinned Python dependency допускается functional-only `--skip-schema-validation`, затем обязательная offline validation сохранённых JSONL в правильном Python окружении. CI выполняет schema validation без skip.

Не устанавливает C_ref, VU feasibility, observer overhead или native precision. [Timing source report](precision-report.md), [ADR0005](../docs/adr/0005-k6-generator-boundaries.md). CPU payload checksum зависит от captured multiplier и проверяется offline T15; online проверяется hex/envelope, не выдуманная ground truth.

`monotonic-workload.mjs` — отдельный direct-only entrypoint по [ADR0051](../docs/adr/0051-monotonic-direct-calibration.md), SDK import `k6/x/arrclock_spike` из [reproducible tool](../tools/k6-clock-spike/README.md). Default workload не импортирует SDK; HTTP/accounting/event outcome logic общая. Opt-in допускается только с `ARR_MONOTONIC_DIRECT=1`, без private host clock endpoint/token. Source markers/summary имеют новые prefixes/kinds и schema1 ns fields, client-event shape прежний. Actual custom executable version/SHA хранится в descriptor, не фиктивном stock version field. Готовность общего monotonic binding/main runner этим не объявляется; native HTTP interval и H2 gate неизменны.

`monotonic-bound-workload.mjs` — отдельный bound entrypoint по [ADR0053](../docs/adr/0053-native-monotonic-producer.md): ARR_MONOTONIC_BOUND=1, без ARR_MONOTONIC_DIRECT, обязательный owned ns endpoint,3setup probes и strict ACK; source/summary prefixes ARR_MONO_BOUND_ANCHOR/ARR_MONO_SUMMARY. Direct entrypoint продолжает запрещать private endpoint/token. Shared executor импортируется без legacy clock side effects: stock endpoint/token validation выполняется в его setup до data arrivals. Native API проверен actual SDK/Go/Python; основной Compose/relay/CLI pipeline ещё не интегрирован. [Команды/evidence](../docs/development/t16-native-monotonic-verification.md).
