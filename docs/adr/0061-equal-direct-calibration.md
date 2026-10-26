# ADR0061 — равные direct-потоки в одном producer epoch

26.10.2026. Принято для ограниченного вспомогательного calibration adapter; main/public API/protocol2 не меняются. Основание и альтернативы — [scoped plan](../architecture/direct-equal-flow-plan.md).

Один arrival scenario назначает запросы replica-1–4 по global work_index modulo4. Общие clock/counters/summary сохраняются. Дополнительный строго валидируемый immutable mapping фиксирует actual endpoints; success/physical records сверяются с ожидаемым target. Per-target cohorts вычисляются из raw, k6 summaries для них не синтезируются. Потоки сбалансированы циклически; независимые случайные arrivals не заявляются.

Reuse scripts.calibration_direct lifecycle/capture/drain/cleanup с explicit equal mode и обязательным monotonic SDK opt-in. Старые single-target вызовы/defaults сохраняются. Quota0 означает отсутствие CFS bandwidth limit и проверяется actual NanoCpus/CpuQuota/CpuPeriod; quota>0 фиксируется в Compose. Общий CPU set реплик совпадает по форме с существующим ResourcesConfig.Replica (один pool для всех реплик), generator pool отделён. Не выдумывать отдельные per-replica CPU sets, которых main config не поддерживает.

Новый adapter даёт observed auxiliary data с manifests/SHA и снимками используемых JS/adapter inputs. Не подтверждает full source qualification, clock accuracy, final resource eligibility или C_ref. Main verifier ещё должен проверять CPU bandwidth controls перед окончательным переносом calibration. Preliminary smoke не заменяет sweep/repeats/headroom/warmup. Все старые operator-stopped artifacts неизменяемы; новая нагрузка разрешена автором26.10, main budget по-прежнему отдельно.

Проверки: selection/default compatibility; foreign/misrouted/duplicate physical records; global accounting и target counts; runtime resource mismatch; failure/cleanup; короткий actual four-target smoke и fresh replay. При failure не retry автоматически. Сохранять первичную причину и все завершившиеся/прерванные попытки.
