# Изолированный clock-модуль k6

Это воспроизводимая техническая проверка для T16 по [плану](../../docs/architecture/calibration-plan.md), не новый основной producer. `k6/x/arrclock_spike` предоставляет общий process epoch, safe-integer monotonic ns и scenario origin из Go `time.Time`. Setup без scenario получает ошибку, а не фиктивный ноль. Модуль не обращается к HTTP, workload class или policy.

Основа строго закреплена: k6 `e0887846143ab176d4b5483c9d52cf3b3e009f1a`. Компилятор — проектный Go1.27.2 linux/amd64; stock release был собран другим компилятором. Собранный executable **не является release archive**: сохранять его фактически сообщённую version/extension list и SHA, не переименовывать metadata в stock2.3.0. Native HTTP timings k6 этим модулем не меняются; H2 precision по-прежнему отдельный gate.

Из Linux/WSL, из корня проекта (Go1.27.2 и Docker Linux должны быть доступны):

```bash
git clone --no-checkout --filter=blob:none https://github.com/grafana/k6.git /tmp/arr-k6-clock-sdk
git -C /tmp/arr-k6-clock-sdk fetch --depth 1 origin e0887846143ab176d4b5483c9d52cf3b3e009f1a
git -C /tmp/arr-k6-clock-sdk checkout --detach e0887846143ab176d4b5483c9d52cf3b3e009f1a
python3 scripts/build_k6_clock_spike.py --sdk /tmp/arr-k6-clock-sdk --output experiment-data/calibration/k6-clock-build --go go
```

Выбрать отсутствующие SDK/output paths. На текущем ПК Go доступен по `/home/igor/.local/share/arr-toolchain/go/bin/go`; передать этот путь через `--go`, если системный `go` другой версии. SDK лучше хранить в native Linux filesystem: обход большого checkout через `/mnt/c` может быть медленным. Builder принимает только exact pinned checkout без tracked changes и чужих untracked files. Два собственных overlay source files добавляются без перезаписи; совпадающие overlays допускаются для новой сборки в **новый** output.

Builder выполняет Go unit vectors, build с vendor/CGO0/trimpath, сохраняет Go build info/version, запускает один fixed4VU fixture native и в pinned owned Docker container с network none. Проверяет epoch/scenario/units/backwards JS-wall fixture и cleanup по ID/name/label. Output содержит исходники overlays, script, source observation, команды/оригинальные stdout/stderr, executable, report, manifest и SHA256SUMS; ошибки не превращаются в PASS. Это artifact integrity/functional evidence, не source attestation, resolution или absolute error bound. `source_verified`, `accuracy_verified`, H1/H2 eligibility остаются false.

Build tag `arrclock_spike` нужен только при overlay в SDK. Основной Go-модуль не получает зависимость на k6. В ignored experiment-data создаётся локальная граница `go.mod`, чтобы сохранённые source snapshots не становились пакетами основного `go test ./...`; frozen raw subtrees не меняются. Системные службы builder не изменяет. Основные load/workload, schemas, image/toolchain locks и main runner пока используют прежний contract.

При timeout/interrupt builder завершает всю собственную POSIX process group и дочитывает stdout/stderr до публикации hashes: оставшийся compiler/linker не должен менять partial executable после manifest. Отдельный Linux test проверяет kill/join/full-stream порядок; Windows runner пропускает эту POSIX-проверку. Docker cleanup независимо проверяет exact owned ID/name/label.
