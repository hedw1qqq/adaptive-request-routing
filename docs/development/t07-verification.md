# T07 — общий health manager

10.10.2026. Health adapter — единственный writer availability в CLI. Lock order health→routing; Pick, Complete+receipt processing и probe-result сериализованы, network вне locks. Active/passive streak независимы; queue_full/client_cancel/not_sent исключены. DOWN/UP создают epochs через публичный SetAvailable. Existing old-epoch pending сохраняется; late outcomes/probes не изменяют новую health state.

Unit tests с fake clock: 3 failures, independent resets, минимум cooldown2s, успешные probes до cooldown не копят recovery, два подряд successes после cooldown, failure сбрасывает recovery. Foreign/copied/duplicate probe tokens отклоняются; один outstanding probe на replica. Clock error на Complete освобождает lease без обучения/health update; Close timeout сохраняет обязательство и разрешает последующий Complete. Snapshot возвращает копии.

Scheduler: один worker/ticker на replica, independent deterministic hash(seed, ID) initial phase; data RNG не расходуется. Readyz по отдельному HTTP transport (без keepalive/proxy/compression, bounded headers/body); context timeout100ms. Отмена scheduler не считается failure, tokens и goroutines очищаются. Один Manager допускает один Run. Повторяющиеся/credential-bearing admin endpoints отклоняются. CLI задаёт admin URLs явно, порт не выводится из data URL. Общие параметры health одинаковы для policies; CLI override deadline синхронизирует FeedbackPenalty с D.

Stress fixture: 16×200 data loops вместе с200 probe results; после drain n=0 и probe slot пуст. Эти counts описывают correctness test, не overhead или экспериментальный throughput. HTTP integration с replica admin fault проверяет 3 passive failures→DOWN, отсутствие upstream при no_healthy, readyz-based recovery и ровно пять data terminal events. Probes не влияют на эти counts.

Проверены unit tests/vet, Linux race всего проекта и focused race после последнего endpoint fix. Real Linux processes: active readiness fault→all-down503/no_healthy→post-cooldown recovery→success; два physical data events, SIGTERM/drain. Ответы проходят schemas. Hosted CI фиксируется отдельно после conclusion.

T10/T11 ещё должны интегрировать и проверить estimator reset (Peak zero/cold, EWMA/DAE priors) во всех policies. T12 подключит transition callbacks к canonical raw/metrics; текущий CLI не выдаёт фиктивные health JSONL. Compose process restart и reconciliation проверяются в T14/T18. Initial availability в CLI UP; измерения нельзя начинать до завершения warmup/readiness gates.
