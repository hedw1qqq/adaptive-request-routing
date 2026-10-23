# T13 — source/timing evidence

10.10.2026. Это source review и functional report, не calibration и не proof абсолютной точности. k6 v2.3.0 binary сообщает commit/e088784614, Go1.26.8 linux/amd64; toolchain.lock хранит SHA256 проверенного release archive. Проектная Go-библиотека использует отдельно Go1.27.2.

## Закреплённые источники

Все k6 links ниже на commit `e0887846143ab176d4b5483c9d52cf3b3e009f1a`, прочитаны через GitHub raw API:

- [execution.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/internal/js/modules/k6/execution/execution.go): iterationInTest использует scenario global iteration, startTime — Unix milliseconds. Уникальность внутри scenario, поэтому генератор использует один scenario, а не два пересекающихся index spaces.
- [tracer.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/lib/netext/httpext/tracer.go): hooks сохраняют UnixNano; Done вычисляет sending+waiting+receiving, excludes initial blocked/connect/TLS. Unix subtraction теряет гарантии monotonic Time.Sub. Native bound не доказан.
- [request.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/lib/netext/httpext/request.go), [units.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/metrics/units.go): Response timings = duration / time.Millisecond как float64. Сохраняем исходное ms и round(ms×10^6), не промежуточное integer ms.
- [builtin_date.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/vendor/github.com/grafana/sobek/builtin_date.go), [runtime.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/vendor/github.com/grafana/sobek/runtime.go): Date.now берёт runtime now, default time.Now, преобразует в milliseconds. Full-call wall clock, storage ns не повышает resolution.
- [ramping_arrival_rate.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/lib/executor/ramping_arrival_rate.go), [helpers.go](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/lib/executor/helpers.go): zero duration допустима; интеграл rate определяет integral crossings. Arrival ровно на границе окончания может отменяться context. P/A/drops сохраняются отдельно, boundary discrepancy≤1 проверяется functional helper; phase accounting уточняет T14.

Request.go создаёт GetBody; [Go1.26.8 transport.go](https://github.com/golang/go/blob/go1.26.8/src/net/http/transport.go) разрешает новое соединение на nothingWrittenError у reused connection. Нельзя утверждать один socket/dial attempt. Один POST без idempotency headers и redirect0 запрещает replay уже отправленного non-idempotent body; это проверяется physical handler counts при reset. Для generator A — число вызовов HTTP, физические router admissions reconciles T15.

## Текущий статус precision gate

| Интервал | Источник / представление | Accuracy status |
|---|---|---|
| Full call, default stock producer | Date.now integer ms → integer ns | 1ms quantization; ±1ms sensitivity, wall-clock limitations |
| Full call, opt-in SDK direct/native | Go monotonic Time.Sub → safe integer ns, source `k6_go_monotonic_spike_v1` | Clock source явно идентифицирован; absolute accuracy/resolution bound неизвестен; ±1ms sensitivity сохраняется |
| Native HTTP | Go Unix timestamps → float ms → round ns | source storage ns; фактическая resolution и absolute error bound неизвестны |
| Offset, default | Date.now − scenario.startTime | process-local wall offset; runner должен сохранить clock origin/alignment |
| Offset, opt-in SDK direct/native | nowNS − monotonic ScenarioState.StartTime в одном process epoch | Не Unix time; direct passive anchor и explicit native bound source различаются, default main/Compose ещё legacy |

`native_error_bound_ns=null`, `native_resolution_ns=null`, `h2_eligible=false`. T16 должен измерить platform/chain и обосновать bound по ADR0002 и matched pilot p99; minimum-positive delta либо float digits сами по себе insufficient. Непройденный gate означает H2 measurement-limited, не failure научной честности.

Ревью 10.10.2026: это **открытый P1 gate до T19**, а не исправленная калибровка. Без δ_native≤min(0.05ms,.005·min(q99_DAE,pilot,q99_noage,pilot)) по трём валидным matched E01 α=.5 pilot blocks нельзя подтверждать5% H2 non-inferiority. При missing/nonpositive reference либо unknown absolute bound зависимое confirmatory H2 не допускается; не заменять его router spans и не объявлять precision подтверждённой по успешным functional fixtures. Проверенный registered plan ADR0007 оставляет precision_gate unverified.

Fixture .1234567ms→123457ns и все unit vectors вычисленные. Backward wall clock fixture отклоняется, missing/invalid native сохраняется null+reason даже у HTTP success. Functional observations не выдаются за timer calibration или исследовательские percentiles.

## Наблюдение T16,22.10.2026

Два последовательных fast-endpoint probes3000rps/512VU/quota4 на текущем Docker Desktop завершились nonzero из-за `invalid/backward client clock`. Во втором `calibration_direct_72332a56eedd` failure-only diagnostic сохранил work_index22772: before1792692860823ms, after1792692860822ms, origin1792692853228ms. Наблюдаемый delta=−1ms; причина в clock/host/runtime chain не установлена. Оба raw сохраняют P=A=90000,D0,C89999 и failed status. Нельзя восстановить отсутствующий client terminal из server/native span, подменить delta0 или назвать полный прогон валидным.

Отдельная clock-only проверка pinned k6 в Docker,4VU×1000000 последовательных чтений без HTTP, не наблюдала regression. Это короткая диагностика, не accuracy/resolution bound и не опровержение воспроизводимого под HTTP сбоя. Per-request clock check не обнаруживает все межзапросные steps. Абсолютные native/full-call bounds остаются неизвестными; H2=false. Дальнейшие повторы данного high-rate профиля остановлены до диагностики; [полные attempts/hashes](../docs/development/t16-calibration.md). Clock source/HTTP timing contracts не менялись.

Следующая независимая8s Go1.27.2-проба на том же Docker CPU set/quota4,16workers,48345422pairs с yield между чтениями сравнила UnixNano с monotonic Time.Sub:16negative wall intervals,0negative monotonic. Самый отрицательный wall delta−1931697ns; wall−monotonic change≈−1933472ns. Все16samples сгруппированы в одном мгновении и согласуются с **одной общей коррекцией**, не16независимыми steps. Это воспроизведение wall-clock discontinuity без HTTP, не абсолютный error bound или проверка именно k6 Go1.26.8. Actor коррекции не установлен. Ubuntu systemd-timesyncd active/enabled, NTPSynchronized=yes; эти flags/его reported precision1us не устанавливают метрологическую точность Docker/k6. Службы и настройки времени не менялись.

Нельзя считать `exec.instance.currentTestRunDuration` готовой monotonic заменой: pinned [execution module](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/internal/js/modules/k6/execution/execution.go) переводит GetCurrentTestRunDuration в float ms, а pinned [execution state](https://github.com/grafana/k6/blob/e0887846143ab176d4b5483c9d52cf3b3e009f1a/lib/execution.go) вычитает UnixNano/start/end timestamps. Exact lib/execution.go SHA `ae8c43303b3044d0c29a9eb8e1bf2bd09d1041695babcf2ebe67ee0192d7ef04`. Другой формат/больше десятичных знаков не устраняет clock source limitation. Raw/source/binary/plan/checksums и next diagnostic decision — T16 evidence/plan.

Автор разрешил одну короткую service intervention; она выполнена после read-only observations: Ubuntu timesyncd временно остановлена41.86s и восстановлена active/running/enabled с readback. Та же8s Go-проба при stopped service наблюдала47577507pairs/15negative wall intervals/0negative monotonic; clustered common wall−monotonic change≈−2.4593ms. Остановки службы недостаточно; actor/absolute bound не установлены. Это отдельный exploratory trial, не precision PASS. Системные настройки/автозапуск не менялись; дальнейших service interventions автоматически не выполнять. Полная traceability — T16 evidence.

## Opt-in direct HTTP source23.10

[ADR0051](../docs/adr/0051-monotonic-direct-calibration.md) сохраняет full-call bracket вокруг одного HTTP call, меняя только источник времени в явно выбранном direct path. Shared process epoch и actual monotonic scenario origin проверены SDK/native/Docker; новые `ARR_MONO_ANCHOR`/`ARR_MONO_SUMMARY` и custom binary descriptor не выдаются за stock k62.3.0. Actual smoke1000 и fast90000requests дали closed records/0drops; [исходные данные](../docs/development/t16-calibration.md). Это functional observation, не абсолютная калибровка. Main host binding ещё legacy, mono path private endpoint/token запрещены. Native HTTP timing не изменён, `native_error_bound_ns=null`, H2=false; min pair/precision storage/положительные интервалы не дают bound. ±1ms sensitivity сохраняется, данные разных источников не объединять для научного вывода.

По [ADR0053](../docs/adr/0053-native-monotonic-producer.md) explicit native bound source уже проверен actual SDK→owned host→controller→independent Python; [evidence](../docs/development/t16-native-monotonic-verification.md). Host error bound остаётся null, width условный, native HTTP timing wall-based и H2=false. Default main/Compose/relay/verifier ещё legacy; native API нельзя выдавать за завершённую интеграцию или precision qualification.
