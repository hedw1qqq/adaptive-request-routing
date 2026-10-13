# ADR0026 — owned run execution identity и source binding

13.10.2026. Scoped senior-architect plan продолжения T15. Protocol2/public API1/formulas неизменны. Ресурсные и научные gates отдельно.

## Проблема и границы

Build/binary proofs ADR0024/25 идентифицируют image, но существующий settings.json не сохраняет actual container.Image. Compose image request и boolean ownership проверка не заменяют retained execution identity. Старые receipts остаются source unknown; current HEAD не присваивается старому run. Generator исполняет bind-mounted load scripts: source gate всего run дополнительно требует immutable committed script snapshot и before/after hashes; app image proof одного недостаточно.

## Последовательность и контракты

1. `compose_settings.go`: additive internal snapshot поля image_id для всех services; entrypoint/command только для app services с explicit entrypoint в generated spec. Два inspections должны иметь тот же image ID; existing inspectContainer проверяет expected image/owner. App entrypoint/command сравниваются с generated spec, включая replica ID/run/config args. Ни full Env, ни token не сохраняются. Mount любого типа, закрывающий `/router`, `/replica` или `/clock-relay`, rejected для app; root mount также rejected. Resource/source/scientific flags не повышаются.
2. Closed committed generator input: отдельная read-only load directory из committed snapshot, immutable pre/post hashes и retained references в run receipt. Не менять runtime bind roots молча: runner получает explicit committed source path; pipeline должен сохранить его связь с source inventory. Provider path translation не считать byte verification.
3. Offline binder: verify complete build/binary/run payload hashes и source snapshot, exact image/context/daemon/commit; all expected app services и owned container IDs, entrypoint/command/mount surfaces. Independently re-decode retained image/binary metadata. Source pass только при полной цепочке app+generator, scope явно в report; existing raw/receipt неизменны. Binary proof labels/hash без проверенных зависимостей недостаточны.
4. Runtime/host capture и canonical manifest после binding: actual GOMAXPROCS/startup/resource enforcement/sample observations отдельно, unknown precision/O08 сохраняются. Native/batch/index integration по ADR0023 далее.

## Риски и validation

Недостаточное source evidence не становится pass; новые fields не backfilled. Inherited auxiliary entrypoint не совпадает с отсутствующим spec entrypoint автоматически: app-only comparison не вмешивается в pinned auxiliary images. Existing resource/network/bind checks сохраняются. App commands whitelist generated explicit arrays; secrets из Env не попадают в snapshot.

Checklist: RED→GREEN negative entrypoint/command/mount overrides; retained image ID against independent actual Docker inspection; serialization excludes Env; full Go/race/vet/build/external consumer и existing Python contracts; actual owned fixture/hosted CI; fresh whole-boundary review; status/Issue update. До выполнения2–4 T15 остаётся In Progress и source unknown.
