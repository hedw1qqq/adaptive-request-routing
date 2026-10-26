# T16 — explicit SDK batch: фактическая проверка

24.10.2026, [ADR0060](../adr/0060-monotonic-sdk-batch-source.md). Это functional/source integration, не pilot comparison алгоритмов. Изменения core —450165b, independent audit —87673a2; дальнейшая диагностическая правка harness сохраняет stdout/stderr до observer failure. Проверки не повышают научные gates.

## Реализованный контракт

`run-batch --monotonic-k6` передаёт owned reference в parent и существующий Compose backend. SDK parent имеет отдельный kind/clock_source и hashed producer-reference.json. Каждый child сверяется с ожидаемым parent mode и exact reference. Executable/descriptor проверяются до parent artifacts и после joined execution до final status. Stock wire, schedule/registration, budgets, ledger, one-attempt semantics и отдельные producer epochs сохранены. Python readers, retention/index/canonical и independent two-run oracle поддерживают explicit mode; metadata producer_source и полный per-run source — разные проверки.

## Committed inputs

`experiment-data/functional/sdk-batch-source-inputs-20261024`:

- app/runner source450165bb1dab1af8878599be1e46c955cc5ba57a,599tracked files;
- image `sha256:4551f3a71a4b86c4d3d359fc9f2be609ec8b7dd8ec748c077dbe5b201847d441`;
- runner SHA `1cc087e9c15409271540e51e2b43c1f39ae76015b0738f3e1f1ce70fdf553671`,16 997 089bytes;
- compiler/image exports/runner buildinfo проверены; SDK dependency/proof из ADR0058 переиспользованы, не пересобраны;
- catalog629files/98 543 529bytes, SHA `35afe581ac97a5626faa853e3474945592c679d1303aac12cab66eed43f5d66a` (`experiment-data/manifests/t16-sdk-batch-source-inputs-20261024.json`).

## Реальные batches

Все roots ниже в `experiment-data/functional/`. Short synthetic config: N4/c4/Q64/deterministic10ms,1s warmup300rps→3s measurement30rps,16VUs, общая CPU0. C_ref1000 — fixture input, не калибровка. SIGINT второй run имеет20s measurement и pending state event12s. Purpose=functional, не зарегистрированный protocol2 experiment.

| Root | Parent | Clients по порядку dispatch | Наблюдение |
|---|---|---|---|
| sdk-normal-batch-20261024 | completed/IOtrue | 390;384 | P390 каждый; drops0;6, gap0; raw/physical closure и cleanup PASS |
| sdk-interrupt-batch-20261024 | invalid/IOfalse | 340;0 | Первый run drops50; второй pre-owner artifact failure; SIGINT не отправлен |
| sdk-interrupt-diagnostic-batch-20261024 | invalid/IOfalse | 384;0 | Первый run drops6; второй pre-owner failure; stderr сохранил точный nonexistent path |
| sdk-interrupt-native-batch-20261024 | aborted/IOtrue | 390;128 | Первый P390/D0; actual SIGINT во втором, cleanup обоих PASS;128client/300router/300physical, reconciliation UNKNOWN |
| stock-normal-batch-20261024 | completed/IOtrue | 389;383 | P390 каждый; drops1;7, gap0; independent legacy audit и cleanup PASS |

Первые SDK normal run IDs: br_5ef74b54d06989101c71a73458a36fb2 и br_2e78fc4bad896379fe361dcdf0821e70. Полная app/image/runner/SDK/5JS source chain каждого дала PASS (`sdk-batch-source-audit-20261024/batch-verification.json`). Это не превращает второй run с drops6 в valid data. Parent producer_source PASS подтверждает bound reference metadata, не абсолютную точность SDK clocks.

General batch audit сохраняет integrity/schedule/ledger/run_binding PASS. SDK/stock normal run_quality FAIL из-за drops; aborted execution FAIL и неполные events UNKNOWN — ожидаемые сохранённые состояния, не основания для автоматического повторения. Initial driver ошибочно требовал CLI exit0 для любого general audit и остановился; последующие drivers учитывают exit1, отдельно проверяют structural gates и false eligibility. Raw predecessor не изменён. Stock/SDK counts не сравниваются как эффект политики или генератора.

## Диагностика runtime path

При втором child runner на `/mnt/c` `os.Executable()` вернул `/Users/…/runner/experiment`, и lstat получил ENOENT. Конкретная причина внутри WSL/kernel не доказана. SHA исходного runner совпал,30read-only checks не воспроизвели сбой. Для обоих invalid batches свежие queries того же daemon подтвердили отсутствие owned containers/networks; receipts cleanup=false для не созданного owner не исправлялись.

Native copy `/home/igor/.local/share/arr-toolchain/batch-runtime-450165b-v2-20261024/experiment` создана exclusive/read-only, совпадает по SHA/size с original до и после SDK SIGINT/stock batch. Metadata — `sdk-batch-native-runner-v2-20261024`. С этим placement SIGINT и stock regression прошли. Никакого prefix fallback, caching os.Executable или отключения identity guard в production code нет. Первый copy-driver на system Python3.10 не поддержал hashlib.file_digest; пустой native directory и driver сохранены, исправленный v2 выполнен pinned Python3.12.1.

## Retention и проверки

Normal SDK archive/restore:144files/3 541 299bytes, inventory SHA `da7a5f37e858265ee8c898288ea61898b823ad7b01817a2b0315a03ba16ff3ef`. Interrupted SDK:143files/2 808 346bytes, SHA `1234cd64b53cc68c6ba9b1ebcad3f4618a2e4044eaa7ad54f14917abd4b9722e`. Fresh restored audits совпали с originals, index storage check PASS, четыре canonical envelopes остались UNSEALED. External shared executable не размножается в archives.

Полный Python400tests OK/3Windows skips до последнего oracle test; затем10focused checks PASS и на Windows, и на Linux. Полные Go tests/vet/build, Linux full и external consumer race PASS. Actual normal/SIGINT/stock harness выполнялся с Go race. Negative vectors покрывают wrong/mixed mode, foreign/caller-mutated reference, preflight no-artifacts, late binary mutation, cancellation, index/archive/restore. Итоговый CI привязывается к последнему PR head отдельно; прежний87673a2 CI40087922956 all3SUCCESS не заменяет checks последующих commits.

Повторная проверка без нагрузочного повторения:

```text
python -m tests.batch_check --input <SDK-normal> --monotonic --verify-daemon
python -m tests.batch_check --input <SDK-interrupted> --monotonic --interrupt --verify-daemon
python -m scripts.batch_verification audit --input <batch>
python -m scripts.batch_verification verify-index --input <retained-index>
```

Полный source audit использует explicit new app build/binary/runner roots и existing SDK rebuild/source/dependency roots; pinned WSL Python3.12.1. General audit exit1 при preserved quality FAIL ожидаем; не ослаблять validator ради exit0.

## Локальный каталог и оставшаяся работа

`experiment-data/manifests/t16-sdk-batch-source-20261024.json`:1012files/26 690 516bytes, SHA `084f6f43f3fcc2ffda5480866f74bf9d4681ff1dbb9fcdd86b95cdd18c082a11`; обе linked input catalogs и все rows независимо перепроверены. Включены failed predecessors, exact drivers/logs, source audit, archives/restored copies/indexes/envelopes и native-copy evidence. Всё на том же ПК, independent backup=false.

Далее direct calibration/headroom/warmup и ограниченный matched pilot; подготовлен отдельный six-run monotonic replica1 probe365/375rps, seeds1001–1003,512VU,10+20s, CPU0 и8–11, generator quota4. Его результаты не относятся к этой batch acceptance. C_ref=null; native H2 error bound, H1 alignment, resource coverage/isolation, T17 full eligibility и main budget ещё открыты. T15/T16/T17 не закрывать.

## CI36: zero-read stats при завершении генератора

CI40092640581/head10cc719 прошёл Go/schemas и упал в stock CLI batch:354clients, cleanup=true/IOtrue, error chain runtime collection/ErrDockerOutput/context canceled. Исходный engine probe body не попал в failure dump, точная причина этого CI-сбоя остаётся unknown. Новая bounded failure диагностика сохраняет summaries и последние2projected runtime/engine probes; arbitrary Docker inspect/Config.Env не выводятся.

Отдельная local lifecycle-проба без HTTP установила конкретный ранее не обработанный случай: before=running, k6 естественно завершился с exit0, stats API вернул well-typed объект с `read=0001-01-01T00:00:00Z`, after=exited в той же generation. Decoder немедленно возвращал ErrDockerOutput, не выполняя after-inspection. Новый regression test воспроизвёл fatal вместо существующего generation_stopped (RED), после минимальной коррекции стал GREEN.

Typed zero-read marker выдаётся только после проверки JSON/types/ID/counters; Values не возвращаются. Read выполняет прежний bound after snapshot. Только подтверждённый same-generation stop генератора использует existing unavailable classification; running zero-read, другой image/epoch, malformed counters и auxiliary stop остаются errors. Raw сохраняется, CPU/memory не получают фиктивные нули, retries не добавлены. Python offline result остаётся UNKNOWN/resource_verified=false. Schemas/public API/алгоритмы не менялись.

Проверки: full Go tests/vet/build, Linux full и external consumer race PASS;12focused Python engine/metadata contracts PASS. Workflow YAML разобран, embedded diagnostic Python compiled. Actual stats body / plan / control / SHA и RED→GREEN logs сохранены; первые diagnostic attempts использовали неподдерживаемый `--no-summary` и сохранены failed/exit255, v4 с исправленной командой завершился exit0. Это ошибка отдельного probe driver, production generator command не менялась. Все4owned containers удалены по verified IDs/labels. Catalog `experiment-data/manifests/t16-engine-zero-read-20261024.json`:41files/718 977bytes, SHA `96938b96adc52080a5734cff94d7e638def5138034bb39dabcaf81f266266eeb`. Исходный CI failure не объявляется ретроспективно доказанным zero-read случаем; новый head требует полного CI.

Итог: exact601b75c CI40118474119 прошёл go/schemas/container-functional all3SUCCESS; PR36 mergedccd6ff85af0098fde972eacf8d24e81005398f77. Это functional integration evidence; научные precision/resource gates не повышались.
