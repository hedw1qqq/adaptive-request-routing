# T15 — общий offline audit native runs

18.10.2026. Реализована native-ветвь `scripts.verify_run` по [ADR0034](../adr/0034-native-and-batch-verification.md). Это часть T15; общий batch audit, canonical job join и per-attempt index ещё требуются.

## Использование и смысл результата

```powershell
.venv/Scripts/python.exe -m scripts.verify_run --input tmp/t15-native-verification-20261018/native-api
.venv/Scripts/python.exe -m tests.native_run_check --input tmp/t15-native-verification-20261018
.venv/Scripts/python.exe -m unittest tests.test_native_verification
```

Первый CLI применим к произвольному bounded native run, второй — только к конкретной тройке functional fixtures. `receipt_kind` выбирает closed schema/layout. Native config должен соответствовать ResolveLoad, принимать только state events, иметь полный уникальный набор admin IDs/origins и neutral k6 config. Проверяются boot identity/run IDs, timeline/config, raw/parsed clients, request/work identity, summary/arrival accounting и conditional producer binding. Все payload входят в receipt map; лишние Compose artifacts не расширяют native scope. Aggregate file/byte/event limits и inventory до/после остаются общими.

`observations.native_clients` содержит проверенный клиентский счётчик и измерительный cohort. `events` остаётся UNKNOWN: это межкомпонентное reconciliation, для которого native не сохраняет router raw. Boot observation не означает physical completeness. Source evidence для Compose не применяется к native. Environment/runtime/resources/precision/measurement completion остаются UNKNOWN с конкретными причинами; research/H1/H2 false.

Client stream создаётся Go recorder лениво. Если receipt заявляет zero terminals, отсутствующий файл сохраняется как `stream_present=false`, status UNKNOWN; raw всё равно разбирается и должен не содержать client records. Ненулевой count без файла — FAIL. Completed receipt с zero-terminal producer-contract fixture не скрывает известные drops: generator FAIL и arrival counts остаются в отчёте. Этот крайний случай синтетический; фактический all-drops completed run с pinned workload не заявлен.

## Фактические проверки

Предыдущий CI `125d022 / 38723901580` повторно проверен: go, schemas и container-functional завершились SUCCESS. Он относится к предыдущему milestone.

Свежий Linux test `go test -race ./internal/experiment -run NativeRunLive -count=1 -v` с pinned k6 и заново собранным experiment executable: PASS, 13.82 s. Raw: `tmp/t15-native-verification-20261018/{native-api,native-cli,native-cli-cancel}`. API и CLI: по89 clients/router terminals,13 payload hashes,5 control rows. Общий Python audit: planned90/actual89/drops0/gap1; native config/generator/timeline/clock/integrity PASS. Cohort по60 terminals; это functional fixture, не научная выборка.

| Run | SHA256 execution-receipt.json |
|---|---|
| native-api | `c4e76efa182a602c5af5597a9105747d56bf733f728859b52e557fc5dda24ab1` |
| native-cli | `5f2ac8d0fc84e5e6dec28050909bce4951e8dd842f25222b0d6b93fe64a2c0d7` |
| native-cli-cancel | `5a2f9d81a06930f6c2ac5c5aec9cf390b2ef0b40f7b6d7916613f7b8796040d1` |

SIGINT: CLI nonzero, child joined, aborted receipt сохранён; clients0, stream отсутствует, generator summary отсутствует. Execution/timeline FAIL, generator/events UNKNOWN, clock binding PASS. Counts planned/actual/dropped/gap не заполняются без summary. Raw inventory всех трёх runs совпадает до/после аудита. Offline reports отдельно: `tmp/t15-native-verification-reports-20261018/`. Старые actual native fixtures от11.10 повторно прошли тот же checker без изменения исходников.

Synthetic negatives: duplicate client/boot, foreign/missing boot, aliased/credential-bearing admin origin, process fault, inconsistent conditional interval, raw mismatch, extra/unlisted payload, kind substitution и aggregate event budget. Негативные случаи пересчитывают receipt hashes, поэтому проверяют semantic validation сверх SHA. Полный Python suite:160 tests PASS. Независимое read-only review текущей границы не нашло незакрытых P1/P2; zero-terminal крайний случай имеет RED→GREEN regression. Обновлённый `tests.native_run_check` вызывается существующим hosted native fixture step; его новый CI после push проверяется отдельно.

## Остаётся

Native verification не закрывает T15 и не выдаёт scientific seal. Следующий шаг ADR0034 — общий serial batch ledger verifier с сохранением всех attempts, явной canonical job identity и immutable index. Source/runtime/resource/precision/completeness prerequisites основной серии остаются независимыми.
