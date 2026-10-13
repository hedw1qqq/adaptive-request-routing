# T15 — runner provenance и полный source binder

13.10.2026. [ADR0027](../adr/0027-runner-provenance-and-source-binder.md). Реализованы наблюдение actual runner executable до/после RunCompose, отдельная сборка cmd/experiment из committed snapshot и offline binder app image + generator scripts + runner. Protocol2/API1 и научные gates не меняются.

## Контракт и команды

Сначала `scripts.build_provenance` создаёт новый snapshot полного commit и pinned image; `scripts.image_binary_provenance` сохраняет экспорт и actual ELF metadata; `scripts.runner_provenance` компилирует native runner из того же snapshot. Все output directories свежие, доказательства не перезаписываются. Runner compiler — exact locked SDK; старый bootstrap может только найти явно заданный SDK, затем используется selected executable с GOTOOLCHAIN=local. Captures не исполняют binaries.

```powershell
.venv/Scripts/python.exe -m scripts.runner_provenance --build-evidence tmp/BUILD --output tmp/NEW-RUNNER
.venv/Scripts/python.exe -m scripts.source_binding --repo . --build-root tmp/BUILD --binary-root tmp/BINARY --runner-root tmp/NEW-RUNNER --run-root tmp/RUN
.venv/Scripts/python.exe -m scripts.verify_run --input tmp/RUN --source-build-root tmp/BUILD --source-binary-root tmp/BINARY --source-runner-root tmp/NEW-RUNNER
```

Для source pass запускать сохранённый compiled runner с app image из BUILD и generator SourceRoot из BUILD/source. Binder заново проверяет Git objects, source inventory, все proof payload hashes, image layers/config/ELF/buildinfo, runner metadata и observed executable SHA, actual owned app execution/settings и generator execution snapshots. Сверяет private/readable scripts с committed files. Missing historical proof — unknown; known contradiction/failure marker — fail. Дополнительный report сохранять вне immutable run tree. `verify_run` source options all-or-none; его exit1 при generator drops остаётся корректным даже с source pass.

## Подтверждённые проверки до commit

- Python full suite: 113 tests PASS; Windows Go tests/vet/build и Linux full race/external consumer race PASS; format/diff checks PASS.
- Actual runner build из ранее сохранённого c3b40fe snapshot: `tmp/t15-runner-build-qogap9xe/evidence`, Go1.27.2, SHA256 `abd286f06be687f41e890ce225da8bd11b9497c9f16e321c98fe4a75d3ea8119`. Bootstrap1.23.6 корректно разрешил locked SDK. Это compiler proof, без полного run binding.
- Actual API fixture `tmp/t15-runner-observation-normal-20261013`: TestRunComposeLive PASS162.46s; independent daemon/raw/timeline/43payload hashes audit PASS. Before/after executable 11582464 bytes, SHA256 `10eb225e85bd5be8132af288814cac4d099c503202a680a95e64551b6b2b0f66`, Go1.27.2/windows/amd64 совпали. Это Go test executable, не cmd/experiment source proof.
- В этом fixture planned390/actual383/drops7/gap0: generator gate **fail**, другие реализованные gates pass; source/runtime/precision/completion unknown. Functional completion не означает пригодность данных к исследованию. Report: `tmp/t15-runner-observation-normal-20261013.observed.json` вне raw.
- Fresh whole-boundary reviewer: actual generator execution не был связан, failure marker ошибочно терялся при missing proof, empty/multiple inspect не отклонялся явно. Исправлены с negative tests. Дополнительный review compiler selection/verifier bridge/CI не выявил P1/P2; YAML/heredocs/bash syntax проверены.

## Actual committed full-chain run

Commit `58389f1509dff9a20bb9b8b67d3a1e79877e9d5c`, evidence root `tmp/t15-full-source-3hj4aebj`: snapshot357files/2160141bytes, inventory `d741c9c52f85dd753aa5bd91f116c44905ff353af36349233ebc8a3afca4b67d`. Image `sha256:100370ba6ddece1b66621e7ee2a23136ee557c67aace6670dd75d99aaeb01bf9`; native runner Go1.27.2/windows/amd64 SHA `0ff16e7cca4cb5d8b54d49653f1b485a049e79547181b94d6cb5e970f32e5116`. Runner собран из build/source и запущен с generator SourceRoot этого же snapshot.

Run `functional_source_3hj4aebj` completed/CLI exit0, actual daemon cleanup/raw/timeline/43payload hashes PASS. Offline binder и optional verify_run source gate **pass** для всей app+generator+runner chain; immutable full run inventory52files/1269864bytes SHA `07c3e2c70d1bdceaeb72fcdd65ae004dc06aaa1c92a900d6a872f2805fb3f2e3`. Before/after executable match. Original receipt остаётся functional и не backfilled. Внешний verification.json хранит independent source result.

Planned390/actual386/terminal386/drops4/gap0: generator gate **fail**, classification `quality_invalid_generator_drops`. Standalone source_binding CLI exit0, strict verify_run CLI exit1 по качеству нагрузки; oracle не переписывает gate. Runtime/precision/measurement_completion unknown, research/H1/H2 false. Никакого scientific result.

Actual negative: отдельная копия runner evidence с изменённым последним байтом executable отклонена source binder (`fail`, source_dependency_or_identity_invalid). Повторная проверка неизменённого оригинала pass. Negative report хранится отдельно; оригинальные proofs/raw не изменялись.

CI c63fb432 / 38460229964 all3SUCCESS подтверждён. CI нового58389f1 / 38465429946 ещё выполняется (Go/schemas SUCCESS, container-functional in progress). T15 In Progress: runtime/host resources по [следующему плану](../architecture/runtime-evidence-plan.md), canonical manifest/seal, native/batch integration и immutable attempt index остаются обязательными. Source pass доказывает consistency относительно trusted capture/OS/daemon, не authorship, точность времени или научный результат.
