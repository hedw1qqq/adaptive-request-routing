# T17: временные ряды, выбор реплик и ECDF — 22.10.2026

[ADR0046](../adr/0046-raw-event-figure-inputs.md) добавляет V03/V04/V05 к [первому шагу figures](t17-figures-verification.md). Это проверка реализации аналитики на известных synthetic данных и сохранённых functional событиях. Новые нагрузочные эксперименты не выполнялись; результатов H1–H3 и подтверждения точности измерителя нет.

## Реализованный путь

`analyze_run` выполняет fresh audit и создаёт один hash-bound snapshot каждого JSONL stream. Все адаптеры используют этот run-local snapshot; aggregate budget учитывает уникальные прочитанные записи. Позднее добавление schema всё равно валидирует cached rows. Исходный `verify_run` не менялся. Итоговый inventory/receipt/source guard повторяется, поэтому изменение raw после вычисления не превращается в опубликованный результат.

`analysis.event_series` сохраняет:

- V03: 5 s send cohorts, последний partial bin с собственной шириной, p50/p95/p99 успешных full-call durations, ошибки/SLO, actual send rate, cohort goodput и отдельные completion rates. Target rate — exact rational integral LoadPlan с hold/ramp/zero-duration jumps; это не округлённый planned iteration count. Applied/first-age bands условны; при missing binding planned timestamp не подставляется. Ранние окна 0–1/1–5/5–60 s имеют counts и явный nominal conditional timing basis.
- V04: selection shares и age flags по всем reserved receipts; selected `n_before` отдельно от sampled snapshots обоих candidates. Ненаблюдавшиеся inflight/age cells имеют null и причину, наблюдённый idle zero остаётся zero. Эти means относятся к decisions, а не к равномерным моментам времени или server queue. В каждой ячейке сохранены знаменатели; missing selected n не допускает среднего по неполному subset.
- V05: grouped successful full-call duration counts, ECDF=P(X≤x), CCDF=P(X>x), отдельные counts/error mass и work classes. Ошибки не становятся success durations. При превышении 4096 distinct values/class/run вся кривая unavailable с причиной, а не усечена; counts и bin quantiles остаются доступны.

Renderer рисует отдельные run lines/facets без усреднения window p99 и без request-level CI. V04 имеет общую шкалу каждого показателя и pagination; V05 показывает class-conditioned curves для mixture. Все картинки имеют DESCRIPTIVE/data label и hashes. При all-errors временные bands не скрывают надпись об отсутствии успешных latency samples; ECDF остаётся только таблицей с причиной. Старый analysis artifact без event inputs не получает восстановленные из p99 curves.

## Проверки и найденные ошибки тестов

Добавлены 8 event-series tests и 3 event-figure tests. Проверены exact hold/ramp/jump/partial integrals; send/terminal/drain границы; histogram duplicates, CDF/CCDF и error mass; all-errors/empty classes/overflow; sparse candidates, idle zero и known age; aggregate bounds/foreign rows; schema validation при cache reuse; изменение raw после calculation; repeatable PNG/SVG/CSV и conditional labels.

Полный Python suite: **317 tests OK, 1 Windows skip, 173.497 s** (`tmp/t17-event-figures-python-20261022.log`), до финальных age-counter fields и all-errors annotation. После добавления counters — **17 focused tests OK, 51.712 s** (`tmp/t17-event-figures-final-focused-20261022.log`); после annotation и дополнительного all-errors test — **3 figure tests OK, 19.587 s** (`tmp/t17-event-figures-annotation-20261022.log`). Текущий набор содержит 318 tests; этот локальный полный запуск не приписывается финальной ревизии. Общий CI проверяет финальный checkout отдельно.

Два обнаруженных дефекта были в новых проверках: ожидание 66 bins E03 ошибочно выводилось из 330 отправок вместо протокольных 300 s; исправлено на 60 bins. Негативный cache test первоначально попадал в более раннюю receipt-hash защиту; теперь rehash тестовой копии проверяет именно final inventory mismatch. Защиты production не ослаблялись. На immutable render проверены байты повторных exports, а не только успешный exit code. PendingDeprecationWarning старого colormap setter устранён применением поддерживаемого установленной библиотекой `with_extremes`.

## Сохранённые свидетельства

| Файл | SHA256 | Наблюдение |
|---|---|---|
| `tmp/t17-event-series-final-20261022/analysis.json` | `d639baa0a822c10f165d61f83f2bf2a0fecdfde820bc352afb1bfbad7fade56b` | Fresh CLI: 3 synthetic batches, 11 audited raw runs, 9 calculated runs; nonselected attempts и aborted slots сохранены. Все 3 primary comparisons имеют неполное nominal coverage, subset inference не создан |
| `tmp/t17-event-figures-final-20261022/figures.json` | `fe53a545a135c0ab3ec39803fffcbeac3207e7ddaa64debab1f8fafa4d9456cd` | Новый immutable export: V02/V03/V04/V05/V10/V11/V12 rendered, V07 table_only, V01/V06/V08/V09 not_implemented. Verify: storage_only, 10 003 217 bytes, scientific flags false |
| `tmp/t17-event-series-go-corrected-20261022/summary.json` | `ce68d06df65b8eea6fc2bf742bdf98a3b876e5075c36dec91c49ea391843b56f` | Actual Go resolver → 8 configurations → synthetic closed raw → Python: 12 transitions; E08 96 bins, E07 72, остальные 60. Sparse data не создали adaptation/lag |
| `tmp/t17-event-series-retained-20261022.json` | `50ee19a32afc60023a8c6b5f29910d03423f557c73b4aea2b5ff4bf0a420d2ce` | Retained actual functional run `br_4651faed27d2b663cbed03b4732eb9d3`: 90 sent/90 success, один partial visualization bin; сохранён до финального добавления per-bin age counters |

Raw inventory actual functional run: `9c9d2a9ca9daf4f06e83b8064690a8a1a0ad8bd0db486db31399e51b06e50e02`; final raw guards прошли. Conditional alignment не стал absolute accuracy. Native Go resolver использован из уже сохранённого functional build; это проверка реальных Go DTO contracts, не source-bound научная аттестация нового checkout. Go production code не менялся.

PNG V03/V04/V05 просмотрены: читаемые axes/legends/footnotes, явная synthetic маркировка, разные denominators, серая маска пропусков и zero observations различимы. Этот просмотр не проверяет статистические гипотезы. Старые exports не перезаписаны.

## Повторение

Из checkout с установленными exact `requirements/analysis.lock`:

```powershell
.venv/Scripts/python.exe -m unittest tests.test_analysis_event_series tests.test_analysis_event_figures tests.test_analysis_figures
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_*.py'
go build -o tmp/experiment-event-check.exe ./cmd/experiment
.venv/Scripts/python.exe -m tests.transition_config_check --experiment tmp/experiment-event-check.exe --output tmp/event-config-check-new
```

Tests создают собственные synthetic inputs, private temporary outputs и удаляют только свои test directories. Последний output должен отсутствовать. Для фактических архивов использовать descriptor из [CLI specification](../adr/0043-immutable-analysis-cli.md), затем:

```powershell
.venv/Scripts/python.exe -m analysis analyze --inputs tmp/inputs.json --output tmp/event-analysis-new
.venv/Scripts/python.exe -m analysis figures --input tmp/event-analysis-new --output tmp/event-figures-new --data-label "DESCRIPTIVE FUNCTIONAL DATA"
.venv/Scripts/python.exe -m analysis verify-figures --input tmp/event-figures-new
```

Для synthetic архивов label обязателен `SYNTHETIC TEST DATA`. Локальные `tmp` artifacts не выдаются за файлы чистого checkout; приватное резервное хранилище raw ещё не выбрано. Unit/integration fixtures воспроизводят известную арифметику без этого архива. Максимумы: 128 time bins/run, 4096 distinct durations/class/run, 1 million table rows, 512 figures, 2048 payload files. Default figure input/output 64 MiB, explicit maximum 256 MiB; превышение отвергается без final directory. Полная серия требует отдельного ресурсного расчёта T19.

## Остаток T17

Доступны 8 adapters, весь T17/AC12 не закрыт. Следующие независимые задачи — V06 saturation и V09 ablation с exact registered rates/matched config identity. V01/V08 нуждаются в calibration/overhead inputs. Physical E11/E11b class queue/occupancy, complete measurement/precision/sample/freeze/exclusion eligibility и clean independent reproduction обязательны. Эти требования не заменены успешным render или storage verification.
