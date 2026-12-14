# T17: V08 microbenchmark adapter

Продолжение30.10: [ADR0066 accounting family](t16-accounting-collection-verification.md) добавила full/lean collection/reader/отдельные V08 panels. Actual12one-cycle functional cells проверены; старый policy raw сохранил IDs/digest. Fast HTTP и performance/source/precision/eligibility gates открыты. Ниже исторический checkpoint28.10.

28.10.2026. Реализация [ADR0064](../adr/0064-overhead-analysis-adapter.md), зависит от collector PR45. Новый read-only `analysis/overhead_inputs.py`, `analysis overheads`, отдельный kind observed_overhead_calculation и V08 table/PNG/SVG работают через существующие publisher/renderer. Public Go, HTTP, алгоритмы, main phases и raw-артефакты не менялись.

## Что проверяется

Reader повторно вызывает raw stdout/manifest/identity/unit verifier, сохраняет все planned slots и проверяет inventory до/после и перед publication. Root/output overlap, повторные roots и byte-identical copies отвергаются. Collection/sample/block IDs namespaced полным inventory; process_id здесь логический ID sample, не OS PID. Сопоставление учитывает observed host/toolchain/source files, affinity/GOMAXPROCS, mode/benchtime/seed; unknown context изолируется по collection. Пределы16roots/512files/32MiB per root/256MiB total. Нет средних p99, CPU ratios, CI или решений H5.

V08 показывает individual process points по N, отдельно C1/C64: elapsed ns/op, process CPU ns/op, B/op, allocs/op и Pick wait ns/op. CPU включает runtime/GC/harness, Pick wait не включает Complete; это не HTTP CPU/request. Functional smoke всегда получает NOT PERFORMANCE ESTIMATE, pilot — NOT CONFIRMATORY. Fast HTTP/lean reference имеют отдельные unavailable rows/nulls/reasons и coverage.incomplete_sections; status rendered не означает полную приёмку E10.

## Проверки

Known synthetic fixtures проверяют arithmetic/units/identity, failed/not-started rows, grouping host/mode/unknown, bounds/duplicates/late raw/source mutations, CLI raw-only descriptor, no-overwrite, boolean/nonfinite rejection, CPU null и обязательные labels. Fixtures не являются performance observations. Первоначальные tests воспроизвели отсутствие модуля; отдельный regression выявил платформенную сортировку Path: Windows/Linux давали разные collection IDs. Исправлен ordinal filename order, raw не переписывались.

Итоговый Windows suite **471tests/3skips/exit0**,10own focused PASS. WSL/Linux9non-renderer tests PASS; renderer в этом local WSL venv не запускался из-за отсутствия Matplotlib. Windows renderer использовал pinned analysis.lock; Linux hosted CI отдельно. Временная подмена платформы в fixture ограничена generation phase, не распространяется на реальный renderer. Self-review выполнена; независимого внешнего reviewer не было.

Actual Win/Linux reader agreement: collection276c7b4243fb2435b67c766bd5a4c9a62164d3ae2e7ffa2f90eb55487d358c52, series9f98b9cb97648b72e0808493aa35dda6dab46455f652d05a83ddeaff737173c0, full DTO digest `f1ccc0ef4fc26a63ed9aeef1b25924db2420828ee2088fc3b60fe6e574d82669` одинаковы. Это проверка воспроизводимости reader, не независимые новые performance repeats.

## Реальный replay без новой нагрузки

Implementation commit `c67e72bfcd03af5d407b63f5ca2fdc8b261b5d9f`. Прочитан ранее сохранённый `experiment-data/overhead/e10_smoke_native_20261028`: source b60195d,18cells×1cycle, mode functional_smoke/performance_sample=false. Manifest SHA256 `b536fe4c4af4b1640e01a10360b17df7d1a2a06b2668f0b5158bed80c9778040` и все raw hashes не изменились.

Команды overheads→verify→figures→verify-figures завершены exit0. Analysis `experiment-data/analysis/v08-overhead-20261028`:21691bytes, SHA256 `c66626bf667f20110b5d27c6b2d0a3ac78ebe03c3d642c9f33944e52e04c608e`. Figures `experiment-data/analysis/v08-figures-20261028`:610845bytes, catalog SHA256 `9adf2e391f1b21817258667d3b81ce30244c5071a4f7ec4f0bae2146792cd3eb`. Table20rows:18process samples +2unavailable sections. Обе PNG просмотрены: C1/C64, n9processes/panel group, явная smoke-пометка, без error bars/агрегации. CSV/SVG и exact raw/config references сохранены. Перекрывающиеся markers не означают отсутствие точек. Значения этого одноциклового smoke нельзя использовать для ranking/выбора параметров/защиты H5.

Старый V01 figure catalog с not_implemented V08 по-прежнему читается current verifier: SHA2560027779ea144066cd760547f50c1053dda1ad3e074fe22e1696093b989df4cb9 unchanged. Старые primary/calibration artifacts не reseal; новые artifacts без E10 имеют V08 unavailable/no_source_rows.

Descriptor `experiment-data/analysis/v08-inputs-20261028.json` содержит только `{"overheads":[{"root":"../overhead/e10_smoke_native_20261028"}]}`. Для повторного расчёта выбрать новые output paths:

```sh
python -m analysis overheads --inputs experiment-data/analysis/v08-inputs-20261028.json --output experiment-data/analysis/v08-new-analysis
python -m analysis figures --input experiment-data/analysis/v08-new-analysis --output experiment-data/analysis/v08-new-figures --data-label "FUNCTIONAL WIRING ONLY"
```

## Сохранение и открытые условия

Local catalog `experiment-data/manifests/t17-v08-20261028.json`:31files/751977bytes, SHA256 `63c2937ba7e5834f38ba9ccf3dd5e73a3198f32a8b8bd2bf51d006eb64ec46f3`; все entries повторно rehashed. Proof/source/logs/recipes находятся в `experiment-data/analysis/v08-verification-20261028`; parent raw catalog770files указан ссылкой. Independent backup=false. Новых Go/HTTP/performance runs0, процессы checks/replays завершены.

V08 microbenchmark adapter доступен, **полный E10/T17 не принят**: fast HTTP и lean inputs/adapter coverage, complete eligibility, independent clean reproduction, source/resource/CPU precision/H5 controls остаются открытыми. Formal/pilot E10 performance samples0. H1/H2/H3/H5/scientific/source/precision/qualified_overhead flags false; C_ref=null, native H2 bound unknown. Следующий measured pilot требует отдельного плана и свежей готовности ПК; main budget отдельно. Hosted CI/merge не заменяются локальными PASS.
