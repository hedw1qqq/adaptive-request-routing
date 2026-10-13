# T15 — runtime reader и административные observations

14.10.2026. [ADR0028](../adr/0028-linux-runtime-observation.md), первый программный шаг [runtime plan](../architecture/runtime-evidence-plan.md). Router и replicas предоставляют GET /admin/v1/runtime только на admin listener. Closed schema1/protocol2, actual process identity/GoVersion/GOMAXPROCS, bounded proc/cgroup1/2 reads; unavailable=null+reason. Replica boot совпадает с physical marker. Один concurrent read, excess503, no arbitrary paths/Env; response≤32KiB.

## Actual functional evidence

`tmp/arr-functional-370e584aab12`, source revision ещё uncommitted во время сборки: источник image не объявлен committed source proof. Command `.venv/Scripts/python.exe -m scripts.compose_functional --control-check` PASS, owned cleanup verified. Engine observation `docker info --format '{{.OSType}} {{.CgroupVersion}} {{.CgroupDriver}}'` дал `linux 1 cgroupfs`. Это Linux engine domain, не Windows physical host.

Сохранены18 runtime JSON files:15 per-service raw observations и3 aggregate captures по5services (`before-restart`, `after-restart`, `after-traffic`). Independent Python schema/identity/value audit PASS, совпали actual memory limit536870912bytes, affinity/effective CPUs0–11, GOMAXPROCS1, Go1.27.2, v1 counters всех router/4replicas. Exact resources re-audit всех5captured responses также PASS; global runtime_verified/resource_verified/research_results остались false.

Replica-4 before boot `34318bf29b9371d8e67d8b0a75d582c8`, после owned stop/start `1b629f5e21103cb9567702d5701771db`; endpoint согласован с physical boot API. Same-boot process CPU counters не уменьшились до/после traffic, разных boots не складывали. Process RSS и cgroup memory counters сохранены раздельно. Functional load90planned/89actual/89terminal/0drops — fixture, не научная серия.

Первый probe `tmp/arr-functional-58f04ced99e8` FAILED на v2-only expectation. Исследование actual engine выявило v1; принят mapper и добавлены unit fixtures до следующего run. Этот failure не переписан в success. Новые captures сохраняют per-service response до validation, чтобы ошибочный run не терял диагностику.

## Review и checks

Fresh whole-boundary review нашёл3P2: foreign mount root проходил v2 guard; grouped unavailable reasons принимались с заполненными fields; duplicate/stopped container мог получить текущий endpoint response. Все три воспроизведены RED→GREEN. Mapping требует correct root; audit проверяет consistency групп; capture требует ровно один running regular container на service, использует его loopback port mapping и проверяет image/container/generation после чтения.

Distinct v1 mapper review не выявил P1/P2. Исправлен отдельный P3 RED→GREEN: missing cpuacct.usage нельзя объяснять cpu.stat reason. Проверены v1 merged/separate controller roots, ancestor suffix и отказ читать parent counters, traversal/ambiguous/malformed/symlink/bounds, sentinel outside supported profile, ns/usec conversions. Unsupported layouts остаются unknown.

Windows full Go tests/vet/build PASS; Linux full Go race/external consumer race PASS; full Python120tests PASS; format/diff checks PASS. CI58389f1/38465429946 и b5010d5/38466254542 all3SUCCESS подтверждены. Hosted CI этого нового reader milestone проверяется после commit; local actual v1 run не доказывает actual v2 behavior на другом host.

## Граница и следующий шаг

Это per-process observation, не полный runtime/resource gate или scientific seal. Пока RunCompose не сохраняет periodic resource-samples.jsonl и эти endpoint observations; engine/runner-host/generator domains ещё требуют capture, sampler cancellation/join и coverage, offline runtime verifier и canonical manifest. Leaf cgroup limit не доказывает ancestor limits или isolation; VmRSS approximate. Нет power-plan/clock precision/observer-effect подтверждения. Не закрывать T15 и не делать H1/H2 claims.

Следующий разработчик переиспользует RuntimeObserver/RuntimeRecord, schema и `audit_runtime_observation`, а не создаёт второй kernel parser. Main/pilot capture должен читать только owned endpoints и reconcile boot/generation, сохранить raw с hashes, затем независимо сравнить Config, HostConfig requests и observed constraints. Локальные snapshots и большие raw остаются в ignored tmp/private storage.
