# T16 — остановленная автором группа replica-2–4

24.10.2026. После заявления автора «пк свободен» начата заранее заданная группа18individual direct jobs,365/375rps×seeds1001–1003. **По следующему указанию «закончи эксперименты мне нужен пк» группа остановлена, новых измерений не запускать до новой готовности автора.** Это остановка по запросу автора, не доказательство дефекта или перегрузки.

26.10 дополнение: автор вновь подтвердил свободный ПК и ограниченные измерения. Седьмой сохранённый run97b9797e6d57 прошёл fresh independent audit11250records без повторного traffic. Control/stop artifacts24.10 не переписаны; ниже описано фактическое состояние именно на момент остановки. Старая группа не завершена до18jobs. Следующий реализованный шаг — [equal-direct adapter/smoke](t16-equal-direct-verification.md), а не автоматическое продолжение старого controller.

## Фактически сохранено

Профиль совпадал с предварительным [replica-1 probe](t16-monotonic-replica-calibration.md): c4/Q64/deterministic10ms/256bytes,512VU, warmup10s+measurement20s, replica CPU0/quota1/GOMAXPROCS1/512MiB, generator CPUs8–11/quota4/2GiB, monotonic SDK. Порядок replica IDs вращался между seeds; внутри текущего первого блока seed1001 выполнены обе rate для replica-2, затем3, затем4.

| Replica | rps | Seed | full-call success p99, ms | Errors | Run suffix |
|---|---|---|---|---|---|
| replica-2 | 365 | 1001 | 19.525866 | 0 | b5680442591c |
| replica-2 | 375 | 1001 | 21.718106 | 0 | 363b1d0946a7 |
| replica-3 | 365 | 1001 | 21.398444 | 0 | f4c37ae7b4c7 |
| replica-3 | 375 | 1001 | 23.306438 | 0 | 267ef68af21b |
| replica-4 | 365 | 1001 | 23.027514 | 0 | 343d66b6a570 |
| replica-4 | 375 | 1001 | 34.623807 | 0 | ea73951d1f0a |

Эти6runs прошли independent raw/client/physical/source/accounting audit, generator drops0. На момент остановки седьмой run `calibration_direct_97b9797e6d57` (replica-3/375/seed1002) завершил измерение и cleanup, но его независимый audit был прерван SIGINT контроллера. Он сохранён как **audit pending**, не добавлен в принятые6строк. Остальные11jobs не запускались. Не выдавать эту неполную группу за три повтора или закрытую калибровку.

375rps прошёл SLO в первом повторе replica-2–4. Это отличается от прежней replica-1 группы, для которой готовность ПК тогда не фиксировалась. Не объединять их автоматически в одну аттестованную quiet-host population; не считать375найденной верхней fail-границей новой группы. p99 разных runs не усреднялись, confidence intervals не рассчитывались.

## Остановка и проверка ресурсов

Контроллер получил SIGINT при ожидании independent audit; его finally восстановил исходный fixture image tag. Исходный control сохранён со status=failed/error=KeyboardInterrupt; причина operator stop записана отдельно, старые artifacts не переписаны. Свежая проверка Docker подтвердила отсутствие ARR containers/networks и восстановление image `sha256:2790d9d7ad82f3211c2e858be8d8360336cbcc303bea423ede65faa36c630625`. Контроллера, auditor и arr-k6 процессов не осталось; unrelated services не изменялись. Все9frozen source hashes сохранились.

Local roots: `experiment-data/calibration/monotonic-replicas234-repeat-plan-20261024` (plan SHA `0b5189e10b3e57afeefb363c201225d34e333627f289a1e87ecc949e5a5fe0e9`), соседний `monotonic-replicas234-repeat-control-20261024`, отдельный `monotonic-replicas234-operator-stop-20261024` (stop.json/recipe/SHA256SUMS) и7run directories с префиксом calibration_direct_. Каждый run сохраняет original streams, manifest и SHA256SUMS. Общий18-run exporter подготовлен, **не запускался**: его precondition completed18 не выполнен. Catalog/figures полной группы не заявляются существующими.

Final C_ref=null; aggregate/final-resource/headroom/warmup/native precision/H1 alignment/scientific gates открыты. Local-only storage, independent backup=false. T15/T16/T17 остаются открыты. [Следующий aggregate plan](../architecture/direct-equal-flow-plan.md) описывает ещё не реализованный adapter; новые нагрузочные работы требуют новой готовности автора. Независимые инженерные работы возможны, но автоматически продолжать stopped controller или запускать оставшиеся jobs нельзя.
