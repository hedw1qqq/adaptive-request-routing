# T15 — prepared inputs и fresh batch canonical projection

18.10.2026. Реализация [ADR0035](../adr/0035-prepared-inputs-and-batch-manifests.md). Protocol2/public API1 не изменены. Новых нагрузочных экспериментов не проводилось: ниже offline audit прежних actual raw и отдельно synthetic contract fixture.

## Реализовано

PreparedBatch сохраняет exact normalized Go plan/templates и original registration/pilot-selection JSON strings. Descriptor SHA/size включает LF файла; snapshot≤8MiB, reserve учитывает2×bytes. Executor проверяет immutable snapshot и Sync до schedule/dispatch. Functional fixtures/legacy без capture совместимы, не получают придуманные исходники. Новый embedded schema включён в обе allowlists Go validator.

Python проверяет exact string hashes без повторной сериализации, profile/common-template consistency, registration parameters и pilot-selection metadata. Captured full plan позволяет binding без внешнего plan.json. Отдельный supplied plan должен согласоваться с capture; его exact bytes сохраняются в index и проверяются повторно перед publication. Независимые compiler/source/pilot raw prerequisites не выводятся из этих проверок.

`seal_batch_run` заново проверяет batch/raw и получает canonical job из schedule/ledger/retained config join. Известные series/block сохраняются при других blockers, envelope остаётся unsealed. Cached index не принимается как источник identity; arbitrary series/block override отсутствует. Legacy functional series/block=null. Все попытки, external claims и paired-attempt quality остаются отдельными gates.

## Команды

```powershell
.venv/Scripts/python.exe -m scripts.batch_verification audit --input <batch-root> --output <fresh-index>
.venv/Scripts/python.exe -m scripts.batch_verification verify-index --input <fresh-index>
.venv/Scripts/python.exe -m scripts.canonical_manifest seal-batch --input <batch-root> --run-id <br_32hex> --output <fresh-envelope>
.venv/Scripts/python.exe -m scripts.canonical_manifest verify --input <fresh-envelope>
```

Для unsealed `seal-batch` возвращает1 с сохранённым отчётом; verify — storage-only. Destination новый и вне raw, перезапись запрещена. Optional --canonical-plan используется для exact external plan; --recorded-root задаёт исходный absolute batch path при переносе Windows/WSL, IO остаётся в --input. Не передавать эти flags storage-only verify. Общие bounded files/bytes/events и source-root arguments прежние.

## Проверенные артефакты

Новые локальные outputs в tmp/, summary `t15-prepared-inputs-evidence-20261018.json` не tracked. Inventory каждого raw одинаков до/после index+seal. Все index/envelope storage-only проверки PASS.

| Raw | Output suffix после t15-prepared-index-/t15-prepared-seal- | Identity/quality |
|---|---|---|
| compose-batch-normal-20261012 | normal-20261018 |2runs, observed/not_needed, quality FAIL; block/series null |
| compose-batch-interrupt-20261012 | interrupt-20261018 |2runs, fatal/not_started, quality FAIL; block/series null |
| batch-cli-normal-20261013 | cli-20261018 |2runs, observed/not_needed, quality UNKNOWN; block/series null |
| t15-prepared-inputs-race-20261018/canonical-repeat | captured-20261018 |**Synthetic metadata**,6runs, external_invalid/observed; capture+plan+join PASS, quality FAIL; selected attempt2 S1/block2006 |

Actual inventory SHA неизменны относительно [предыдущего audit](t15-batch-verification.md). Synthetic captured inventory SHA `0593bcdb4ce6228e4b121b57b8a090be696512c91d2438fc716aa0553a2b5af1`; inputs SHA `8dd4f467dee072ef97cde4d4b4400742ea21acf0b57e0dde66b05fbbe7d56e0e`; captured plan SHA `7a607c07ff4981a61cf095c84bd17e6d4bfca9c83e43f9a3e86055c5c04ee1a9`. Encoder LF делает capture hash отличным от строкового plan hash. Все четыре envelopes **unsealed**, research_results=false.

Отдельно материализован именно aborted child `br_a1922c2c556ac572dd74e64ab98e5b82` из interrupt raw в tmp/t15-prepared-seal-aborted-run-20261018: unsealed/storage-only PASS, execution и timeline FAIL, raw inventory неизменен. Незавершённый run не теряется и не становится external exclusion.

## Проверки

- Windows Go test/vet/build и Linux `go test -race ./... -count=1` PASS; Linux synthetic export дополнительно проверен Python с explicit recorded-root mapping. Go tests проверяют fractional Cref, immutable copy, byte budget, source registration change после LoadRegistration, mismatch до dispatch и snapshot presence до callback.
- Python180 unit tests PASS. Go→Python checker подтверждает exact strings/auto captured binding/index/known projection, incomplete plan negative и registered default/pilot metadata. Default registration metadata PASS не science; nondefault pilot остаётся UNKNOWN до independent referenced raw validation.
- Fresh read-only review: один P2 позднего изменения source во время staging index. Два RED→GREEN regression triggers (raw file и whitespace external plan после verify_index) теперь отменяют publication и удаляют staging. Canonical sibling-mutation negative тоже PASS. Остальных конкретных P1/P2 reviewer не обнаружил.
- Предыдущий main1b03640 / CI39144923606: все3 jobs SUCCESS. CI нового milestone проверяется отдельно после push; workflow расширен fresh batch seal actual normal/interrupt/CLI/SIGINT, а не только index storage check.

## Что ещё требуется

T15 In Progress: independent source-bound compiler reproduction, registration referenced pilot raw provenance и вся остаточная приёмка. Machine/resource/coverage/precision gates не объявлены пройденными. Затем аналитика T17, интеграция T18 и calibration/pilot T16 по зависимостям, freeze T19. Main confirmatory series здесь не запускалась и требует отдельного бюджета. Это artifact/identity milestone, не результат сравнения алгоритмов.
