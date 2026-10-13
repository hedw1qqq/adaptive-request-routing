# T15 — committed source и local image build evidence

13.10.2026. [ADR0024](../adr/0024-committed-build-provenance.md) реализован поверх ADR0023. **T15 In Progress:** actual binary buildinfo/hash mapping, конкретный run image binding, runtime capture, canonical manifest и batch index ещё требуются. Наличие build-provenance.json не переводит scientific source gate в pass автоматически.

## Команды

Root checkout, pinned Python venv, Git и для build — Docker desktop-linux/платформаlinux/amd64. Output обязан отсутствовать; commit передаётся полным40hex SHA. Не передавать branch name как будто он frozen commit.

```powershell
$commit = git rev-parse HEAD
.venv/Scripts/python.exe -m scripts.build_provenance --repo . --commit $commit --output tmp/source-only-example
.venv/Scripts/python.exe -m scripts.build_provenance --repo . --commit $commit --output tmp/build-example --build --context desktop-linux
```

Prepared-only не запускает Docker. Build имеет timeout600s, stdout/stderr caps2MiB; transient failure не повторять в тот же output. Все source bytes получены из Git objects, а не copied dirty checkout. Checkout dirty записывается отдельно; untracked пользовательские docs/presentations не затрагиваются и не входят в snapshot. Generic source limit2000files/64MiB; command/tree metadata bounded. Built image не имеет user tag и не заменяет existing fixture image; используется через exact image ID. Никакого registry push/deployment/prune.

Output содержит source.tar/source/, snapshot-provenance.json, при build — intent/logs/iid/inspect/Docker version и build-provenance.json либо failure evidence. Статус built требует exact iid↔inspect/labels/platform/daemon, unchanged source inventory и payload hashes. Documents публикуются atomic no-replace после fsync. Источники/raw не исправляются для прохождения.

`source_dirty=false` описывает snapshot; это не заявление о чистом checkout. Git mode и нормализованный host_mode раздельны; Windows modes отличаются от POSIX. Builder reference и requested Go version не выдаются за observed binary compiler. На текущем этапе compiler/runtime/resource/H1/H2 flags false, observed_binary_go_version=null. Даже совпавшие hashes не доказывают авторство или доверие к daemon.

## Проверки

Fresh review:2P1/1P2 — replacement refs подменяли source, failed fsync оставлял parseable built proof, inventory не замечала mode/types. Каждый probe RED→GREEN. Дополнительно mutable prepared contract rejected до Docker IO; source.tar binding проверяется. Timeout с inherited child pipe воспроизведён и исправлен через bounded async subprocess transport. Root/pipe closure не называется verified termination всего external build tree при timeout.

- Windows Python3.12.1: focused12/12PASS; full suite81/81PASS.
- WSL Ubuntu22.04/Python3.10.12: focused12/12PASS, включая POSIX inventory/no-replace publication.
- Actual corrected revision: source commit `4f73618a1059ee74c0331f0c9c9cc0f50959f64e`;332files/1970715bytes; checkout_dirty=true, source_dirty=false.
- Private ignored output: `tmp/t15-source-v2-parent-yf8tm_fh/evidence/`.
- Source inventory SHA256: `91059b6c66b0436630a3f4c28d918d322edb0db6e2f66a8778b39208c2780eab`.
- Built/independently inspected image: `sha256:8a171ccdcd0b260fda4a30a9ce61f04287a6545ef93dea8fa30596347847130e`.
- Docker context desktop-linux, daemon `738d5353-5b71-4d29-a39d-cd76b8387570`; before/after source and all8 retained payload hashes match. Compiler/runtime claims remain false; workload experiments не запускались.

Earlier pre-review output `tmp/t15-source-parent-l498j5y6/evidence/` retained unchanged и не используется как proof новой corrected revision. Ничего не перезаписано. Verifier commit4f73618 подтверждён CI38411516210 all3success, включая general completed/aborted raw reconciliation. Hosted source-build milestone проверяется по своему commit после push.

## Следующая задача

Capture binary bytes/buildinfo из actual output image, сравнить compiler/platform/CGO/module/build settings и hash каждого router/replica/clock-relay. Bind source/image proof к exact owned run startup/settings images. Добавить independent host/runtime observations и canonical manifest/checksum seal. Старый dirty image не переатрибутировать. Затем general native/batch verifier, immutable index/exclusions/restore integration; T14/T15 не закрывать до полной приёмки.
