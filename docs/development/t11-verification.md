# T11 — DAE и варианты

10.10.2026: A07/default,no_age,single,no_explore и A06/with_age интегрированы в public routing. Все семь policies и зарегистрированные variants доступны CLI и внешнему Go consumer. Formula acceptance проверена локально; hosted CI фиксируется отдельно.

## Проверяемая семантика

Dual-timescale updates используют одну delta и меняют timestamp после обеих оценок. Score — `(n+1)*max(Min,f,s,beta*min(oldestAge,D))`; age вычисляется из всех живых leases, включая старые epochs. При beta0 age исключён; equal tau даёт равные estimators. DAE values не decay при Pick/Snapshot. Peak/with_age добавляет max к результату единственного штатного Get и сохраняет cold penalty.

Matched configuration fixture разрешает только beta и label variant между DAE/no_age; независимого tuning нет. Policy не получает worker count, work_class, timeline или ground-truth speed. В тесте изменения выбора более медленная cost формируется через настоящий eligible feedback, затем проверяется выбор до завершения pending request.

## Контрпримеры и gates

- Long-job/free-worker fixture: одна старая задача/три свободных worker, score100 ms против36 ms на другом endpoint; worker counts — только пояснение synthetic fixture. Это ограничение эвристики, не измеренная регрессия производительности.
- Completion order: два feedback100/10 ms в t=.5 s; slow-first f=66.8908502945702 ms и s=18.564632376763646 ms, fast-first f=s=10 ms. Значения вычислены по формуле, не являются результатами эксперимента.
- Age threshold20 ms, capD, пустой pending list; beta0; stale cost сохраняется до fresh feedback, который может восстановить её; single tau; Peak cold/age max.
- Common health recovery fixture на всех восьми latency policy/variant profiles: три passive failures→DOWN, cooldown→два successful probes→UP; estimator reset, retained old n/A, late completion без обучения и passive streak. Это закрывает отложенный estimator gate T07.
- Общие terminal kinds/clock failure/Snapshot RNG invariance/concurrent lifecycle распространены на DAE. Consumer и CLI проверяют все registered variants.

До реализации public DAE/with_age tests FAIL на New; после — PASS. Windows `go test ./...`, `go vet ./...`, `go build ./...`; Linux full race и external consumer race PASS. Mathematical fixtures не research data. Raw trace observer/counterfactual invariance — T12; process restart/Compose и реальные experiment timelines — T14/T18. Эффективность, точность k6 и main readiness пока не подтверждены.
