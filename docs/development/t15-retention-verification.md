# T15 — bounded offline retention: команды и evidence

13.10.2026. Реализован storage envelope по [ADR0023](../adr/0023-artifact-verification-and-retention.md). **T15 In Progress:** general verifier, canonical manifest, source/runtime proof, batch exclusions/index ещё требуются. Архив не scientific seal.

## Использование

Из root checkout, Python из pinned `.venv` (создание по README). Source — закрытый owned run/batch с execution-receipt.json; output обязан отсутствовать. Команды не запускают Docker и не изменяют raw:

```powershell
$source = 'tmp/batch-cli-normal-20261013'
$archive = 'tmp/example-retained.zip'
$restored = 'tmp/example-restored'
.venv/Scripts/python.exe -m scripts.artifact_retention inventory --input $source
.venv/Scripts/python.exe -m scripts.artifact_retention archive --input $source --output $archive
.venv/Scripts/python.exe -m scripts.artifact_retention verify --input $archive
.venv/Scripts/python.exe -m scripts.artifact_retention restore --input $archive --output $restored
```

Paths приведены для имеющейся local fixture; в clean checkout подставить собственный закрытый output runner. `--max-files`/`--max-bytes` задают limits. CLI возвращает inventory JSON/exit0 только при успехе; нарушение — stderr reason/exit1 без вывода найденного credential. Сохранять полный inventory вместе с приватным storage index; большие ZIP/raw не добавлять в Git. Для CLI restore no merge/no overwrite; частный staging публикуется целиком после проверки. Пустые директории не представлены; все files/bytes сохраняются.

Payload лежит под payload/, внешние retention-manifest.json/checksums.sha256 относятся к envelope. Source canonical manifest, если существует, — обычный payload; checksum envelope не заменяет его verification. Полный archive после передачи проверяется независимо по `verify` и trusted inventory. Изменение inventory+payload злоумышленником не выявляется как подмена авторства только SHA256.

## Проверки текущей ревизии

Fresh независимое ревью нашло4P2: missing payload/null hash; secret filename case; unbounded source copy; ZipFile parsing до member limits. Все воспроизведены failing tests, исправлены; дополнительные forged EOCD/count и short/growing-copy probes проверяют границы.

- Windows CPython3.12.1: `python -m unittest tests.test_artifact_retention` —16/16PASS.
- WSL Ubuntu22.04, CPython3.10.12: тот же suite —16/16PASS, включая no-replace существующей пустой destination directory.
- Full pinned Python suite: `python -m unittest discover -s tests -p 'test_*.py'` —52/52PASS.
- Actual offline v2 archive/restore, источник и original directory не изменены:

| Source | Files | Payload bytes | Retained status | Сравнение |
|---|---:|---:|---|---|
| tmp/batch-cli-normal-20261013 |91|2553276|completed|original before = ZIP inventory = restored = original after|
| tmp/compose-batch-interrupt-20261012 |90|2169438|aborted|тот же exact inventory/bytes/hash equality|

Output: `<source>.retention-v2.zip` и `<source>.restored-v2`, private ignored tmp. Previous архивы не перезаписаны. Полные original raw/ledger/daemon audits относятся к [T14 evidence](t14-batch-runtime-verification.md); offline round-trip не выполняет повторную scientific/daemon проверку restored tree. Абсолютные assignment paths в restored raw сохраняются байт-в-байт, remapping не подделывается.

Hosted CI добавляет archive/verify/restore к собственным новым normal/aborted batch fixtures. Terminal hosted evidence фиксируется отдельно после push; local PASS не называется hosted PASS.

## Следующая работа

General verify_run сначала проверяет immutable receipts/payload/schema/raw/config/sequence relation, сохраняет reasons/unknown tail и отдельные source/runtime/physical/precision gates. Только после provenance capture нового clean build можно подготовить canonical manifest/checksum seal. Старый dirty image source_verified=false не переименовывать в verified по current checkout. T14/T15 не закрывать по storage round-trip.

## Observed Compose run verifier

Реализован `scripts.verify_run` для closed owned Compose run, с ограничениями и отдельными gates из ADR0023. Batch root сначала раскрывается на per-run directories; general batch/exclusions/native/canonical seal ещё не реализованы.

```powershell
.venv/Scripts/python.exe -m scripts.verify_run --input 'path/to/closed/run'
```

Output — observed_run_verification JSON с input inventory SHA256, gates pass/fail/unknown, counts/set differences и boot audits. Exit0 означает отсутствие fail в реализованной границе; **не scientific eligibility**. Source/runtime/precision/measurement completion всегда unknown до следующих milestone. Excess events/bytes/line/nesting, bad hashes/schema/config/raw/duplicate/class/trace contradictions — fail, без правки raw. Default aggregate record budget200000 учитывает все разобранные streams, включая original k6; явно изменить `--max-events` до предела10000000 при наличии memory budget. In-memory indices O(n), не считать этот limit бесконечной масштабируемостью. JSON documents/lines≤1MiB/nesting128.

Fresh review4P2 воспроизведены RED→GREEN: producer raw grammar/order, workload class, trace projection и deeply nested JSON. Focused17tests/full Python69tests PASS. Дополнительно9 JS/Python mix64 workload vectors совпали (seed0/1001/maxuint64, indices0/1/63, fraction.3). Checksums не служат oracle: signed contradictory fixtures с пересчитанными hashes также отвергаются.

Actual CLI reports сохранены в ignored `tmp/t15-observed-run-4gmbmnod/`, source files untouched: три completed run дали exit0/pass observed gates; aborted run —exit1, execution/timeline fail, events unknown(router_without_client), generator unknown(missing summary). Gracefully closed physical streams aborted run могут иметь physical pass; это не меняет execution fail. Во всех4 reports scientific flags false и четыре scientific prerequisites unknown. Для normal planned390, actual390/390/389, gaps0/0/1; это functional accounting, не научные результаты.

Storage commit5b9c622 подтверждён hosted CI38408502695 all3success, включая actual normal/aborted retention round-trip. Hosted verifier commit проверяется отдельно после push. Далее: actual clean-build provenance/runtime capture, canonical manifest, general batch index/exclusions и поддержка остальных receipt kinds.
