# T17 — immutable analysis CLI: evidence22.10.2026

[ADR0043](../adr/0043-immutable-analysis-cli.md): `python -m analysis analyze/verify`, `analysis.artifacts.publish_analysis/verify_analysis`; reuse existing analyzer/source/compiler/reference/retention helpers. Cached reports не вход. Все reports descriptive, scientific hypotheses/precision/freeze не подтверждены. Verify проверяет только3stored files и их hashes/headers, без переоценки external evidence.

## Локальные проверки

9new focused tests OK; **290full Python tests OK,1Windows skip**,134.655s; `tmp/t17-artifacts-python-20261022.log`. Проверены deterministic repeat, original raw inventory, header/tamper/extra file/limits, existing/overlapping/cached inputs до analyzer, bounded failed staging cleanup, late raw/external guard/analyzer-file mutation после fsync, race с чужим final directory и CLI paths/errors/exit codes. Analyzer-source mutation использует только owned copy, production source не изменялся. Fingerprints — observed files, не loaded-code attestation.

Actual CLI analyze/verify на retained `tmp/batch-cli-normal-20261013`:2retained runs/2attempts сохранены, нет canonical comparisons. Output `tmp/t17-publication-functional-20261022`; analysis.json SHA256 `9135a84f7639d0697266e4bbbe810bfac50e351ccbfbc3822182f331df70e02b`. Raw защищён late inventory guard; новых HTTP calls/services не запускалось.

Actual CLI на synthetic canonical metadata/raw: `tmp/t17-publication-canonical-20261022`,3batches/11runs/3primary contrasts; available1/nominal10, summaries unavailable, invalid/aborted attempts сохранены. analysis.json SHA256 `0824cf06d170dc9ac266c76c6b11210ba56bfe3f48a3031d4d88ba065024dea4`. Input descriptors `tmp/t17-publication-canonical-inputs-20261022.json`; independent outputs содержат собственный normalized inputs.json. Это functional pipeline fixture, не observations main.

## Independent compiler integration

`tests.analysis_evidence_check` теперь публикует artifact и дополнительно меняет isolated compiler replay capture **после** staging/fsync. Existing committed compiler build/runner bdc91df, pinned Go1.27.2: actual468jobs/4resolutions reproduced, compiler_reproduction PASS. App source alignment UNKNOWN: synthetic app raw не объявлен source verified. Cached capture rejected до audit; corrupt runner blocked до replay со всеми run reports; mutation во время calculation и после staging rejected, final late-artifact отсутствует; raw unchanged.

Output `tmp/t17-publication-compiler-20261022`. Published artifact analysis.json SHA256 `2f5db6cc92e63493220b1fdcd8be74108ee3b2142cd3e4ae6ccf200b143f7c17`; checker summary хранит отдельный augmented test report SHA, не выдавать его за artifact SHA. Existing CI вызывает этот checker на fresh committed build. [Предыдущий470c186 CI39777424984 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39777424984); новый exact CI проверяется после push. Go production не менялся, новых broad Go checks локально не заявляется.

Повторение с уже существующим Go-generated synthetic raw и новым output:

```powershell
.venv/Scripts/python.exe -m unittest tests.test_analysis_artifacts
.venv/Scripts/python.exe -m tests.analysis_evidence_check --input tmp/t17-periodic-batch-20261022/E01 --build-root tmp/t15-compiler-source-bdc91df-20261019/build --runner-root tmp/t15-compiler-source-bdc91df-20261019/runner --output tmp/publication-check-new
.venv/Scripts/python.exe -m analysis verify --input tmp/publication-check-new/artifact
```

Локальные tmp не включены в Git. Из clean checkout fixtures создаёт existing CI; эти исторические raw paths не обещаны на другой машине. T17 ещё требует complete eligibility inputs/gates, age/health clocks, V01–V12 и clean end-user reproduction. Никаких multiday main/новых пилотных результатов.
