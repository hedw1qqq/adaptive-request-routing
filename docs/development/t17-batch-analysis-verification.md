# T17 — whole-attempt paired analysis,21.10.2026

Реализован `analysis.batches.analyze_batches` по [ADR0039](../adr/0039-whole-batch-primary-analysis.md), [плану](../architecture/analysis-plan.md). Это fresh descriptive pipeline, а не научный результат. Source/compiler/registration/exclusion/precision evidence на этом шаге не аттестуются; scientific conclusion=null, H1/H2/H3 eligibility=false.

## Поведение

Принимаются raw roots и optional recorded_root, не cached reports. Fresh batch audit/captured full plan/template joins и повторный per-run audit предшествуют pairing. Последний guard сверяет все raw inventories после всех вычислений. Бюджеты ограничивают128roots, events/files/bytes per batch и aggregate bytes. Смешанные plans/templates, повторные batch/run/project IDs, cell/block selections и пересекающиеся roots отвергаются.

Выбирается целая observed attempt; все её методы обязаны иметь требуемую completeness. Nonprimary defect исключает весь block; более ранняя external-invalid attempt не достраивает pair и не стирается. Initial verifier analysis_selected=false сохраняется; отдельное descriptive_attempt_selected не является scientific selection approval. Все attempts/slots и individual reports остаются в output.

H1/H2 β-only и H3 full-policy metadata проверяются по config/load/plan/template/cell/block/seeds/order/phases. Expected IDs/n берутся из полного captured plan. При missing/invalid/unselected primary block summary unavailable, без CI по удобному subset. При полном supplied coverage numeric summaries используют те же blocks для всех sensitivity variants; nominal/quantization rules и boundary sensitivity раздельны. Unknown native δ остаётся unknown. Metadata agreement не независимая compiler/source attestation.

## Проверки

7unit tests: expected nominal coverage/roles; matching template/load/seeds/labels/phases; отсутствие subset inference; shared full block set/combined nominal+quantization и изменившееся boundary decision; structural failure; unknown native bound; input budgets/overlap/cached-report rejection; duplicate run IDs под разными batch IDs. Known artificial10-block case проверяет только арифметику, не экспериментальную независимость или precision.

Полный pinned Python suite: **256tests OK,1skip на Windows**,56.194s; `tmp/t17-batch-analysis-final-python-20261021.log`. Windows Go export test PASS; `go vet ./internal/experiment` и форматирование нового Go test file прошли. Linux/WSL pinned Go1.27.2 `-race` для TestAnalysisBatchFixtureExport PASS. Production Go не менялся; broad Go suite локально повторно не заявляется. [CI327b033/39668521794 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39668521794); новый CI отдельно после push.

## Полная synthetic IO chain

Go exporter создаёт actual prepared/executor metadata для E01 block2006, E05a block2006 с repeat и E01 block2007 с отменой до dispatch. Python materializer читает её, создаёт **новые** явно synthetic closed streams и согласованные receipt/ledger hashes. Исходный export не дописывается. Ни сервисы, ни нагрузка, ни pilot/main не запускаются.

Checker подтвердил3batches/11retained runs/13paired variants; для H1–H3 available_n=1 при nominal_n=10,9missing blocks и отсутствие inference. Для E05a выбрана attempt2 целиком; первая attempt и её reports сохранены. Zero-dispatch batch содержит0runs и обе not_started attempts. Повреждение client stream nonprimary Peak/with_age в observed attempt отклоняет весь block. Такое повреждение только в ранее external-invalid attempt сохраняет позднюю целую observation и исходный failure. Проверены input permutation determinism, duplicate raw и late captured-input mutation после вычисления.

Windows export/check: `tmp/t17-batch-analysis-final-20261021` → `tmp/t17-batch-analysis-final-check-20261021`. Финальный код с global ID guard заново дал тот же result; confirmation `tmp/t17-batch-analysis-final-confirmation-20261021.json`, SHA256 `0d7b3d332e29fa3f65c8f6e6daaad519412faf7e5feca347d21c7258b7dcf428`. Global ID guard добавлен при собственном ревью и имеет fresh raw regression; независимое ревью не заявлено.

Отдельно Linux race exporter → Windows Python checker прошёл на `tmp/t17-batch-analysis-linux-race-20261021` → `tmp/t17-batch-analysis-linux-check-20261021`: POSIX recorded paths читаются через explicit mapping, те же assertions. Это cross-platform IO compatibility, не byte equality разных independently generated run IDs. Hosted native Linux Python checker добавлен в CI.

Повторение (новые directories обязательны):

```powershell
$env:ARR_ANALYSIS_BATCH_FIXTURE_DIR=(Join-Path (Get-Location) 'tmp/analysis-batch-fixtures')
go test ./internal/experiment -run '^TestAnalysisBatchFixtureExport$' -count=1 -v
Remove-Item Env:ARR_ANALYSIS_BATCH_FIXTURE_DIR
.venv/Scripts/python.exe -m tests.analysis_batch_check --input tmp/analysis-batch-fixtures --output tmp/analysis-batch-check
.venv/Scripts/python.exe -m unittest tests.test_analysis_batches
```

## Retained functional batch

Свежо прочитан `tmp/batch-cli-normal-20261013`:2runs/2attempts сохранены, inventory до/после одинаковый. Без captured canonical inputs comparisons={} и reason=canonical_inputs_unavailable, никаких придуманных block IDs или source facts. Локальный report `tmp/t17-batch-analysis-functional-20261021.json`, SHA256 `66277420f9bd2ad8da8f2c46bd176c770697931ad28b3c7c8388159ec3e895ba`.

## Остаток T17

Independent external source/compiler/registration/exclusion proof integration и actual scientific eligibility/precision; stabilization/censoring, immutable analysis CLI/provenance, V01–V12 figures и clean reproduction. Current data/source/clock/sample gates не повышены. T17/AC12 остаются открыты; T15 private backup storage и T16/T19 measurement prerequisites отдельно. Многосуточная main не запускалась и требует отдельного бюджета.
