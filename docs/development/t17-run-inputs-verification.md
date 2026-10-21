# T17 — fresh raw→primary cohorts,21.10.2026

Реализован `analysis.run_inputs.analyze_run` по [ADR0038](../adr/0038-primary-run-analysis-inputs.md). Это описательный reader/calculator, не решение H1/H2/H3 и не весь T17. Native bound, absolute fault-clock accuracy, source/job/pair/frozen identity не аттестуются; eligibility всегда false.

## Проверенные контракты

Вход — raw directory, не cached report. Fresh verify_run, bounded hash-bound documents/streams и полный final inventory guard обязательны. Closed generator A=C/zero drops предшествует выделению send cohort; physical/timeline и остальные core gates должны пройти. Known failures сохраняются с null calculation; unknown physical tail не становится нулём потерь. При отсутствующем binding клиентский E01 расчёт возможен, но присутствующий saved anchor отдельно сверяется с raw marker: отсутствие binding не скрывает противоречие anchor. Такой guard добавлен при собственном ревью; независимое ревью не заявляется.

Для E05a join использует config event ID/target, actual send/ACK offsets и producer binding; UTC не вычитаются. H1/H3 получают nominal/conditional_left/conditional_right и три соответствующих quantization variants. Известные synthetic значения при warmup0: nominal60002000000ns, left59998500000ns, right60005500000ns. Это conditional projections, absolute bound=null. Окно за recovery/measurement не обрезается: calculation unavailable. Missing native success timing отключает H2 primary, сохраняя full-call companions. Success blocked/connecting/TLS quantiles используют исходные ms, missing subset не скрывается и overlapping timings не суммируются.

## Проверки

`tests/test_analysis_run_inputs.py`:12tests — closed raw/companions, six variants и known near-SLO effect, no_age comparator, missing/contradictory clock evidence, dropped iterations, unclosed physical boot, foreign origin, missing connection/native timing, поздняя raw mutation после проверки/после вычисления, aggregate event budget и no phase clamping. Используется полный synthetic fixture, а не mocked verdict вместо verifier.

Полный pinned Python suite: **249tests OK,1skip на Windows**,48.339s. Локальный лог `tmp/t17-run-inputs-python-20261021.log`. Предыдущий head ed90890 имеет [CI39664786364 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39664786364). CI нового milestone проверяется после push; это не обещание его результата.

## Go→raw→Python integration

Свежая сборка existing Go resolver с Go1.27.2, Windows/amd64; Go production code не менялся. Buildinfo содержит ed90890 и vcs.modified=true: working-tree build используется только для функционального synthetic test, не source provenance proof. `tests.contrast_config_check` теперь создаёт низкую synthetic C_ref=2, получает5canonical resolutions, строит5полных raw runs с390терминалами каждый и заново проверяет их. C_ref=2 не измеренная calibration; source/runtime/precision/scientific claims отсутствуют.

Каждая measurement cohort содержит300successes. Проверены3configuration comparisons и **13paired variants**:6H1+1H2+6H3. В known fixture H1 conditional-left quantization difference=.2; native conservative effect остаётся null при неизвестной δ. Это искусственный unit input, не эффект алгоритма на нагрузке.

Локальный output: `tmp/t17-run-inputs-20261021/check-final/primary-run-inputs.json`, SHA256 `c1a92b96165dd95e86a6bc75c4c33105942a605899918e2590a6d14343b46362`.

Повторение из checkout:

```powershell
go build -o tmp/t17-run-inputs/experiment.exe ./cmd/experiment
.venv/Scripts/python.exe -m unittest tests.test_analysis_run_inputs
.venv/Scripts/python.exe -m tests.contrast_config_check --experiment tmp/t17-run-inputs/experiment.exe --output tmp/t17-run-inputs/check
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_*.py'
```

Output directory checker должна быть новой. CI уже запускает этот checker с freshly built Linux resolver; никакие synthetic raw не выдаются за реальные experiments.

## Сохранённый functional raw

Заново прочитан completed CLI run `br_4651faed27d2b663cbed03b4732eb9d3` из `tmp/batch-cli-normal-20261013/runs`. Получены90measurement terminals/successes, full-call/native и connection companions; inventory до/после одинаковый, SHA256 `9c9d2a9ca9daf4f06e83b8064690a8a1a0ad8bd0db486db31399e51b06e50e02`. H2 primary unavailable с `primary_duration_not_300s`: короткий functional run не превращён в canonical H2.

Локальный итог `tmp/t17-run-inputs-functional-final-20261021.json`, SHA256 `1e1be089deff19588a47f375636d043353e59c2d0fd3b8498a4ff2bc6163b14f`. Это offline functional evidence; новых нагрузочных/пилотных/confirmatory runs не запускалось.

## Осталось

Whole-batch observed-attempt selection и canonical pair/source identity; сохранение всех invalid/excluded/unstarted slots и nominal n; combined required sensitivities и independently verified precision; stabilization/censoring, immutable analysis CLI/provenance/figures V01–V12. Per-run sensitivities не независимые blocks. T17/AC12 остаются открыты; T15 raw backup storage, T16/T19 measurement prerequisites и бюджет main отдельно.
