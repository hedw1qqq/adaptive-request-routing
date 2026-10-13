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

CI c63fb432 / 38460229964 all3SUCCESS подтверждён. Новый committed full-chain run и hosted CI проверяются после фиксации этого изменения; до их результата source pass не заявлен. T15 In Progress: runtime/host resources, canonical manifest/seal, native/batch integration и immutable attempt index остаются обязательными. Source pass доказывает consistency относительно trusted capture/OS/daemon, не authorship, точность времени или научный результат.
