# ADR0024 — committed source snapshot и provenance сборки

13.10.2026. Scoped senior-architect plan для T15; protocol2/API1/formulas неизменны.

## Проблема и решение

Existing app image собран из dirty checkout и не имеет доказанного соответствия commit. Нельзя задним числом связать его с текущим HEAD. Новый build получает свежий приватный output, полный40hex commit, source snapshot из Git object database и exact pinned builder/runtime references. Snapshot сравнивается с ls-tree blob IDs и mode каждого файла; export-ignore/subst, symlink/submodule, unsafe/case-alias paths или изменения snapshot invalid. Checkout dirty записывается отдельно: `source_dirty=false` означает committed snapshot, не чистоту исходного рабочего каталога.

## Модули и contract

`scripts/build_provenance.py`: bounded subprocess capture → git ls-tree/archive → manual regular-file extraction/byte+Git blob verification → source inventory → optional Docker build → retained build stdout/stderr/iid → independent image inspect → повторный source inventory → provenance JSON. Fresh `--output`, no overwrite. Command argv, explicit cwd/context/commit, без shell interpolation. Context snapshot содержит полный tracked tree; .dockerignore/Dockerfile bytes также связаны с commit. Секретные filenames/content не удаляются молча: build запрещён до scan. Raw scientific events здесь не создаются.

`build-provenance.json` schema1/protocol2/kind committed_build_provenance, research_results=false. Содержит commit/source kind/dirty fields, source files(path/mode/blob/SHA256/bytes), exact tar SHA, Git/toolchain/images lock hashes, builder/runtime/platform/build argv, Docker daemon/context/versions, actual output image ID и raw inspect/log hashes. Для prepared-only image null. Начатый/неуспешный build не помечается built; retained failure evidence сохраняется. Evidence не является подписью автора или гарантом доверенного daemon.

На этой границе source→build command→actual image ID фиксируется, но actual binary compiler/buildinfo/hash mapping ещё требует отдельного capture. `compiler_verified=false`, runtime/resource/precision/eligibility=false. Не выставлять verifier source gate pass только по этому файлу: следующий шаг проверяет image/binary mapping и конкретный run image identity, затем canonical manifest. Старые runs и images не переназначаются.

## State, limits и риски

Default snapshot≤2000 files/64MiB, tree metadata≤2MiB, tar≤payload+8MiB, individual process stderr≤2MiB. Subprocess timeout finite; asyncio public subprocess protocol ограничивает буферы и закрывает pipe transports/root child; secondary closure budget2s. Унаследованный pipe descendant не удерживает blocking reader thread. Termination descendants/BuildKit work не считается доказанной cleanup при timeout; никакого автоматического повторного build. Source извлекается только в новый private owner root. Filesystem mutation после snapshot или build invalid; complete tree hash before/after. Запуск не удаляет images/cache, не делает prune/deploy/push, не пишет в checkout. Docker build может оставить image/cache при отказе: provenance не подтверждена, output retained; uncertain external build state не выдаётся за verified cleanup.

Git commands выполняются без inherited GIT_* redirect и с core.autocrlf=false/core.eol=lf: на Windows обычный archive иначе может выдавать CRLF вместо committed blob bytes. Explicit attributes/export transformations всё равно проверяются по blob hash и при несовпадении rejected.

Все Git reads используют --no-replace-objects: локальные refs/replace не могут связать исходный SHA с replacement tree. Snapshot records содержат Git mode и actual host_mode; на Windows host_mode нормализован ОС (execute bits не переносятся как на POSIX). Before/after проверяют этот host mode и все directory/reparse/special entries, включая extra empty directories. Prepared dictionary должен совпадать с сохранённым immutable snapshot document до Docker IO. Source archive hash проверяется отдельно. Эти проверки не являются защитой от злоумышленника, контролирующего весь trusted source/evidence/daemon.

Provenance documents сначала записываются/fsync в отдельный private temporary file, затем публикуются atomic no-replace hardlink и parent sync. При ошибке публикации собственный verified link удаляется; чужой existing destination не меняется. Не оставлять status=built file после failed file sync. Retained snapshot/build-intent/failure отделены от final success; retries в тот же output запрещены.

Git source object format SHA1 обязателен для текущего40hex contract; unsupported format явный отказ. Папки tar не являются payload, каждый regular file обязан присутствовать ровно один раз в ls-tree. Extraction без extractall; не выполнять содержимое source. Snapshot prepared не запускает workloads. Build разрешён для functional инфраструктуры; никакой confirmatory-series authorization.

## Checklist и validation

- Synthetic Git fixtures: committed snapshot при dirty/untracked checkout, content+mode equality, invalid commit/path/symlink, secret denial, file/byte/command bounds, existing output preserved.
- Archive export transformation/corruption отвергается по Git blob/SHA, missing/extra files — invalid.
- Actual private snapshot от полного existing commit; build по pinned images, iid совпадает с independently inspected image ID, source before/after неизменен, raw logs сохранены.
- Failure не становится built/source verified; никаких invented compiler/runtime claims.
- Fresh whole-boundary review, focused/full tests, hosted CI, Issue/Project/evidence update.
- Далее actual binary buildinfo/hash mapping + run binding/runtime capture/canonical manifest и general batch index. T15 остаётся IP до общей приёмки ADR0023.
