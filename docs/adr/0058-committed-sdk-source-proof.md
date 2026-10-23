# ADR0058 — committed source proof и shared dependency SDK

Принято24.10.2026, scoped senior-architect plan после ADR0056–0057. Цель — связать explicit SDK executable с проверяемыми исходниками и сохранять его один раз как общую local dependency. Algorithms, clock arithmetic, workload и scientific gates не меняются. Не создавать новый builder: переиспользовать scripts/build_k6_clock_spike.py.

## Проверяемый build workflow

1. Existing prepare_snapshot экспортирует **явно указанный полный commit** проекта. Его source_inventory проверяется до/после, исходная рабочая копия и untracked presentation не используются как source. Из snapshot в отдельный builder workspace копируются ровно builder script,2Go overlays,selftest.mjs и images.lock.json; копии сверяются с committed hashes. Output существующего builder располагается в workspace/experiment-data, не изменяя immutable snapshot.
2. Свежий local clone SDK из уже имеющегося cache checkout на e0887846143ab176d4b5483c9d52cf3b3e009f1a; без shared alternates/hardlink dependency. Reproduction может получить этот public SDK commit из официального origin. Tracked SDK tree проверяется целиком до/после, единственные untracked inputs —2exact overlays. Pinned tree содержит4079entries/55064200bytes, включая CLAUDE.md→AGENTS.md: link сверяется как Git blob/readlink, не используется как инструкция и не обходится при чтении compiled inputs. Не расширять общий app snapshot extractor ради этого SDK link.
3. Переиспользовать compiler_environment/resolve_compiler: Go1.27.2 linux/amd64, CGO0/vendor/trimpath/arrclock_spike, compiler hash pre/post; удалить ambient Go/Python/k6 overrides. Docker fixture остаётся локальным, с явно проверенным context/daemon и pinned runtime image. Сохранять exact argv/streams/descriptor/buildinfo и все failed attempts; owned process-group join/cleanup из existing builder не заменять.
4. Первый bounded шаг — реальная clean-source пересборка и SHA-256 сравнение с сохранённым executable. Только фактическое равенство bytes связывает её с существующими runs; несовпадение не исправлять обновлением старых references. В таком случае записать расхождение и отдельно зарегистрировать новую dependency до новых runs.

## Proof и shared retention

Build proof должен связывать own source commit/inventory, SDK base/tree/overlays, compiler/version/settings, exact build command/streams и binary/descriptor hashes. Это operational source/build provenance, не доверенная подпись compiler или доказательство precision. Сам build record сохраняет source_verified=false; общий source binder проверяет цепочку отдельно от runtime/resource/precision gates.

Сохранять executable и точный descriptor один раз в explicit local dependency root, с manifest/SHA и regular-file/size/ELF/pre-post guards. Не копировать66MB в каждый run. Offline reader получает dependency/proof root явно; arbitrary paths из raw reference не открываются. Reference identity/source flag в исходных runs не переписывается. Отсутствующая dependency — UNKNOWN; corrupt/mismatched evidence — FAIL; legacy source path неизменен.

## Границы и проверки

Сначала positive/negative proof tests: wrong commit/overlay/tree/compiler/settings/binary/descriptor, incomplete build/fixture, source mutation и missing dependency. Затем actual rebuild/byte comparison, independent proof validation и один retained shared dependency roundtrip. Обновить source binder/explicit source-evidence options и late guards только после подтверждения shape фактическим build output. Batch registration принимает этот source как отдельную dependency, не как stock k62.3.0. Полная app/runner/image source chain остаётся обязательной для общего source PASS.

Ни snapshot, ни повторяемый build не закрывают C_ref, H2/native accuracy, relative clock assumptions, resource brackets/coverage, isolation или independent backup. Main study требует preregistration и отдельного бюджета. Source proof/retention не должны становиться поводом переписывать готовые producer/coordinator/readers или расширять инфраструктуру за пределы локального ПК.

## Реализация первого шага

Штатные descriptor/reference и committed-snapshot checks выделяются в stdlib-only modules с прежними re-export names; это позволяет проверять Linux evidence в WSL без установки нового analysis environment. Host mode guards сохраняются: Windows не переинтерпретирует права Linux snapshot. SDK source хранится как bounded Git archive и commit object; verifier пересчитывает Git tree/blob hashes, читает единственную известную symlink как данные и ничего не распаковывает. Git archive допускает group-write0644→0664/0755→0775 при неизменном executable bit; world-write/setuid запрещены.

`sdk_dependency` принимает explicit root и сохраняет binary+точный descriptor один раз; `sdk_build_proof` отдельно проверяет source/build/dependency chain. Его `sdk_build_verified=true` имеет scope только SDK и не повышает общий `source_verified`. Полная интеграция этой цепочки с app/runner source binder и batch registration остаётся следующим шагом; текущие general reader gates не получают автоматический PASS.
