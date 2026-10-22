# T17 — figure pipeline step1:22.10.2026

[ADR0045](../adr/0045-descriptive-figure-artifacts.md): figure_data/figures и CLI figures/verify-figures. Implemented5adapters V02/V07/V10/V11/V12; catalog содержит все12IDs и явно not_implemented для остальных7. Это частичная реализация общего T17 scope, не завершённый комплект научных рисунков.

## Проверки

7new tests, **307full Python tests OK,1Windows skip**,182.332s; `tmp/t17-figures-python-20261022.log`. После финальной коррекции nonnegative metric ranges/axes повторены7focused tests — OK; после PNG embedded metadata/wording также exact-repeat export test — OK. `pip check` PASS. Known effect−.1 fraction и native ratio1 не смешаны по scale; observed adaptation0, censor90s и unavailable/no-data различаются. Whole-attempt selection оставляет unselected rows в таблицах без включения в medians. Missing nominal blocks → aggregate effect/CI=null. Nominal slots не удваиваются из-за второго attempt.

Publication negatives: existing/overlap/budget/tamper, extra member, rehashed scientific=true catalog, late same-size inputs payload mutation, late renderer fingerprint и atomic foreign output collision rejected. Stored verifier проверяет integrity/header/file set, не свежесть raw или scientific approval. Repeat export сравнивает все bytes в одном pinned environment. Cross-platform raster identity не заявлена.

Два найденных тестовых дефекта исправлены: generic H3 fixture теперь использует60s, checksum helpers записывают LF bytes на Windows. Rehashed scientific-header negative теперь требует именно header/science-flags rejection, не случайный checksum mismatch.

## Artifacts — только synthetic/functional

| Artifact catalog | SHA256 | Что проверено |
|---|---|---|
| `tmp/t17-figures-release-20261022/figures.json` | `0d1e77b9860bd120ffa5dca28725ba8d022ba63e295c5d2c0a6bb2d865dbab2d` | Actual CLI на3synthetic batches/11retained runs; V02/V10/V11/V12 render, V07 table_only; n1/n10 без subset inference |
| `tmp/t17-figures-known-release-20261022/figures.json` | `f2eb042aa9bfe55a8c4d2f805fe8308868c9872bfad6428013c15a1aac577cf1` | Pure known calculation DTOs, explicit SYNTHETIC / NOT A RUN; все5implemented render paths включая observed0/censor marker/95% CI |
| `tmp/t17-figures-functional-20261022/figures.json` | `49cc6333b5498401a780cbbdf699c1d5c936fe5893220f2329c0214a8b3c7194` | Earlier render revision retained functional batch: только V11 audit facts; canonical effects не придуманы |

Исходные analysis artifacts проверены storage-only, повторные input/source guards выполнены перед publication; original raw/evidence не запускаются и не изменяются. Source analysis SHA, normalized config/raw fingerprints, N/C_ref/rounded rate, exact method/run IDs и renderer/font/pins входят в SVG/PNG metadata и tables.json. Нет перезаписи старых outputs.

PNG V02-H1, V07-page-001 и V10 проверены визуально: labels/units/legend/captions видимы; SYNTHETIC/NOT RESEARCH prominent; ratios и percentage-point differences раздельны. После проверки axes физических nonnegative метрик не показывают отрицательную область. Unavailable V07 не рисуется в0; SVG/PNG файлы для unsupported IDs не создаются. Palette blue/orange + marker shapes, aggregate black/CI lines; без двойных осей.

## Повторение

```powershell
.venv/Scripts/python.exe -m pip install -r requirements/analysis.lock
.venv/Scripts/python.exe -m unittest tests.test_analysis_figures
.venv/Scripts/python.exe -m analysis figures --input tmp/t17-router-diagnostics-canonical-final-20261022 --output tmp/figures-repeat-new --data-label "SYNTHETIC TEST DATA"
.venv/Scripts/python.exe -m analysis verify-figures --input tmp/figures-repeat-new
```

Исторические tmp paths не обещаны на clean host. CI создаёт новые synthetic batch/analysis artifacts и выполняет figures+verify-figures; Python jobs устанавливают exact analysis.lock.1661196 [CI39782391139 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39782391139); новый exact CI после push. Go production не менялся, локальные broad Go checks не заявлены.

Остаток: V01 calibration; V03 event timelines; V04 replica heatmaps; V05 raw ECDF/CCDF; V06 saturation; V08 overhead; V09 ablation. Кроме них complete measurement/precision/sample/freeze/exclusion eligibility и clean reproduction. T17/AC12 открыты; scientific results/main runs отсутствуют.
