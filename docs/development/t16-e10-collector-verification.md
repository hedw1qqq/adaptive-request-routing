# T16: E10 collector и проверка сохранённых шести calibration runs

Следующий checkpoint — [V08 microbenchmark adapter](t17-overhead-verification.md). Отдельный microbenchmark reader/renderer теперь реализован; fast HTTP/lean/H5 coverage остаётся открытым. Ниже описан исторический source b60195d/его проверки.

28.10.2026. Реализован standalone collector `scripts/e10_benchmarks.py` по [плану](../architecture/e10-benchmark-plan.md). Production Go, публичный API, формулы политик, HTTP и protocol2 main phases не менялись. V08 renderer, fast HTTP, lean reference и научная приёмка E10 остаются открытыми.

## Контракт и качество

План содержит явный порядок G3/default×N4/32/128×C1/64, order seed и RoutingSeed1001 существующего harness. Каждая sample — отдельный Go process/count1. Режимы: functional_smoke1×18/benchtime1x; pilot1–3blocks/1–60s; measurement10blocks/180samples. Pilot и measurement требуют отдельной свежей готовности ПК; ни один из них сейчас не запускался.

Сохраняются exact stdout/stderr, plan, source file hashes/commit, Go executable/version/env, affinity/GOMAXPROCS, statuses и manifest/SHA. Парсер сверяет identity, iterations, единицы, platform headers и PASS/exit0. На Linux cpu-ns/op обязателен, на неподдерживаемой платформе отсутствует. Read-only verifier повторно разбирает raw, отвергает подменённый summary даже после пересчёта checksums и не превращает missing в0. CPU включает runtime/GC/harness; Pick wait не включает Complete wait. Collector affinity readback и inherited child settings не объявляются полным runtime enforcement proof.

Existing bounded subprocess helper получил `CommandFailure(ProvenanceError)` с фактически наблюдённым returncode или null. Исходный regression test показал None вместо7 при сохранённых stdout/stderr; после исправления PASS. Сигнатура, пределы, success result и совместимость catch ProvenanceError сохранены.

Windows:37focused PASS; WSL/Linux:36focused/1skip PASS. Итоговый полный Windows suite:461tests,3skips,exit0. Synthetic fixtures не являются измерениями. Linux focused run первоначально выявил symlink executable: теперь запускается и хешируется его конечный путь. Исходные failed logs сохранены в tmp; финальные logs и actual proof перечислены локальным каталогом ниже. Go implementation не менялся, повторный общий Go/race suite этому Python изменению не приписан. Self-review выполнена, внешнего независимого reviewer не было. Hosted CI нового PR проверяется отдельно.

## Реальный функциональный collector

На source `60a63d133934ccd3cf5712a15e2c06bbc0d98172` выполнены18one-cycle cells, но CLI завершился1: Linux renameat2 NOREPLACE вернул errno22 на/mnt/c. Sealed staging45files независимо проверен, затем опубликован штатным Windows no-replace helper без reseal и повторного Go исполнения. Эта исходная CLI failure не переименована в успешный запуск. Recovery proof: `experiment-data/functional/e10-collector-recovery-20261028`; raw `experiment-data/overhead/e10_smoke_20261028`, manifest SHA256 `186839af3d622c3c52863be830d6d9eb452fe71a8262ce249aff23d89f9e74b5`.

Исправленный source `b60195dc16347486b2b27f15976d8692955c084a` выполнил новый functional smoke18cells/1cycle, CLI exit0. Atomic publication проверяется до Go jobs; для WSL/mnt/c выбран explicit Windows Python helper, который проверяет base/stage/target и сам sealed artifact. Unsafe replace fallback не добавлен. Перевод путей выполняет wslpath через structured argv; actual interop preflight и полный collector прошли. На Linux native filesystem поддерживается прежний no-replace publisher. Для Windows helper сохранены отдельные bounded publication logs, sealed payload не дописывается.

Raw `experiment-data/overhead/e10_smoke_native_20261028`:47files/49291payload bytes, manifest SHA256 `b536fe4c4af4b1640e01a10360b17df7d1a2a06b2668f0b5158bed80c9778040`, report SHA256 `8354c630fd7e81c4627b2a373c5e1a2924d551e2e39d7e1aff2345c87b1466a3`. Source clean tracked/untracked code, CPUs0–3/GOMAXPROCS4, original affinity restored. Запуск functional wrapper имел nice10. Fresh Windows reparse подтвердил18available rows/iterations1/identity/units/hashes, performance_sample=false. Всего за обе functional attempts36cycles, **formal E10 samples0**, pilot performance samples0. Эти значения ns/op/CPU/allocs не подходят для ranking/H5 или выбора параметров.

Пример команды данного ПК (только functional smoke, output обязан быть новым):

```sh
/home/igor/.local/share/arr-toolchain/proof-venv-3.12.1-20261024/bin/python -m scripts.e10_benchmarks \
  --mode functional_smoke --go /home/igor/.local/share/arr-toolchain/go/bin/go \
  --publication-python /mnt/c/Users/ivglu/Desktop/диплом/.venv/Scripts/python.exe \
  --output /mnt/c/Users/ivglu/Desktop/диплом/experiment-data/overhead/e10_new_functional --execute
```

Без --execute CLI только печатает план. Перед любым performance pilot сначала зафиксировать plan/source/timing/resources и получить новую readiness; --operator-ready сам по себе не является согласием автора.

## Offline V01: завершение шести сохранённых проб

Первый CLI replay из checkout остановлен техническим timeout1800s, output не опубликован; root/descendant процессы завершились. Все282raw files шести runs повторно rehashed без изменений, failed attempt/логи сохранены в `experiment-data/analysis/v01-sixrun-timeout-20261028`.

Затем existing prepare_snapshot сохранил committed runtime `275bcae228d5342810d8c647836cf2f0b02b253d` в `experiment-data/analysis/v01-sixrun-frozen-runtime-20261028`; inventory SHA256 `2feb31dd0bbce48d3d3c02a76d9dc790f2ee5e00fa877fb028f112c657977465`.19checkout files отличаются только CRLF/LF,96analysis-related файлов сверены с canonical Git contents. Это нормализация source archive, не raw или экспериментальных окон. Python -B не создавал cache files в snapshot. Второй timeout5400s относится только к offline orchestration; технический лимит не меняет научный протокол. Сборка Docker/Go и новая HTTP-нагрузка не выполнялись.

Normal calibrations→verify→figures→verify-figures завершены exit0 из frozen runtime, затем его source inventory проверен повторно. Все6rows совпадают с independent auxiliary counts/p99/errors, controlled series одна: aba68232…. Analysis `experiment-data/analysis/v01-upper1550-110s512-frozen-20261028`:27613bytes, SHA256 `11e6fbb7986c366058565c9daf2b8f32d7f6623e68cc48df924aeba05c8d3d1c`. Figures `experiment-data/analysis/v01-upper1550-110s512-frozen-figures-20261028`:263133bytes, catalog SHA256 `0027779ea144066cd760547f50c1053dda1ad3e074fe22e1696093b989df4cb9`. PNG просмотрен: отдельные run markers/n6, full-call p99, goodput и errors; одинаковые lower points перекрываются. SVG/CSV сохранены. Нет pooled p99, CI, интерполяции onset или квалификации C_ref.

## Сохранение и незакрытые gates

Общий local catalog `experiment-data/manifests/t16-e10-and-sixrun-replay-20261028.json`:770files/9976632bytes, SHA256 `cd6c3cbe6919d0f5324b7377ec964d23b2e74d7cb04079e7cf4cb4c4d13bc165`, entries повторно rehashed. Он включает runtime archive/source, failed offline attempt, оба functional benchmark roots, tests/recipes и normal figures; исходные6HTTP raw связаны отдельными previous catalogs без дублирования. Все данные локальные/ignored, independent backup=false.

C_ref=null, AC09/AC10/T16/T17 не приняты. Нужны individual sweeps/headroom/source/resource/precision/matched pilot, complete eligibility и independent clean reproduction. Для E10 остаются V08 adapter/figures, fast HTTP, lean reference, source/CPU precision/control qualification, performance pilot и отдельное согласование формальной серии. Generic main receipt archive/restore не объявлен совместимым с новым standalone overhead format: собственный manifest не является execution receipt основной серии. Новой нагрузки без readiness не запускать. Все процессы этих checks/replays завершены; неподтверждённый hosted CI не заменён локальным PASS.
