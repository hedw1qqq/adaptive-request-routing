# T16: происхождение и локальное хранение измерительного SDK

24.10.2026. Инженерная проверка по [ADR0058](../adr/0058-committed-sdk-source-proof.md), не результат H1–H3. PR32 с API collectors слит в main как d7510d0231bd6ab3628a38eadaafb3fcb3efb505; exact head9e070819 CI40034125552: go/schemas/container-functional SUCCESS.

## Фактически выполнено

Существующий `build_k6_clock_spike.py` запущен из чистого snapshot commit eff71aa5bbe5f531d28aa930daf9f3be3aaccac1. Из него в отдельный workspace перенесены ровно builder, два Go overlay, selftest и image lock. SDK получен отдельным local clone без alternates/hardlink dependency на прежний cache, с checkout e0887846143ab176d4b5483c9d52cf3b3e009f1a. Полное дерево проверено до и после сборки: 4079 blobs, 55 064 200 bytes. Собственный snapshot содержит 577 source files; его inventory не изменился.

| Свидетельство | Значение |
|---|---|
| Go compiler | go1.27.2 linux/amd64, CGO0, vendor, trimpath, arrclock_spike |
| Compiler executable SHA-256 | 548d3c32f83fa81152f543eb1526be7884cfe0526eb5e9ce29d3eca14786e7e0 |
| SDK Git tree | b6994f47f04e1adf98bc78a1969ac029a0c93271 |
| SDK source archive SHA-256 | 421fdb5ee19288b2e0dc4944e57e564d19442152404f855b40d75f3a6f2947ec |
| Binary bytes | 66 180 953 |
| Original и rebuilt binary SHA-256 | aa0f0e97b5742f25a53b1a4d52909f537eef2dcb635041a33aa3f0d205797c14 |
| Точный original descriptor SHA-256 | fa7bfd1a2450e9c03446df25bc351ab335c465775e839743b2a53c5da658d5b0 |

Оба native/Docker selftest дали 4 VU ×1000 readings с общим epoch и monotonic scenario origin; сохранены команды, stdout/stderr, inspect/remove и подтверждение cleanup. Rebuilt binary совпал с прежним побайтно по SHA-256. Новый descriptor имеет другие наблюдённые временные значения; им не подменяется original descriptor в старых runs.

Одна shared dependency сохранена в `experiment-data/calibration/k6-clock-shared-dependency-20261024`: executable, точный `report.json`, `sdk-dependency.json`, `checksums.sha256`. Проверены hashes, ELF, bounds, неизменность файлов и совпадение с reference из actual Compose SDK run. Пути из reference игнорируются: verifier открывает только явно переданный local root.

## Проверяющие инструменты

`scripts.sdk_dependency capture/verify` создаёт dependency без перезаписи; позднее изменение source запрещает публикацию. Missing root даёт UNKNOWN, повреждённая предоставленная dependency — FAIL. PASS относится только к целостности dependency; accuracy/source/research/backup flags остаются false.

`scripts.sdk_build_proof` ничего не компилирует и не запускает сохранённый executable. Он заново проверяет own commit/snapshot, Git commit object SDK, реконструированное Git tree и каждый blob в bounded archive, committed overlays/builder, pre/post records, compiler controls, exact commands, build manifest, raw fixtures, cleanup и извлечённый через Go buildinfo. Единственная SDK symlink CLAUDE.md→AGENTS.md читается как данные, архив не распаковывается. Input hashes и snapshot проверяются повторно в конце.

Shared descriptor и committed-snapshot checks выделены в stdlib-only modules с прежними import names. Linux host modes проверяются в WSL; Windows-попытка отклонена с `source host mode changed`. Попытка установить analysis dependencies в WSL не завершилась: сеть недоступна; Windows download также не нашёл pinned rpds wheel. Системные пакеты не устанавливались. В итоговом verifier сторонние Python dependencies не нужны. Отдельный промежуточный Linux unit run выявил затенение имени переменной в новом test helper; исправление и повторная проверка сохранены отдельно от исходного failed attempt.

## Воспроизведение

Из WSL в корне checkout с доступным исходным own commit:

```sh
python3 -m scripts.sdk_build_proof --repo . \
  --rebuild-root experiment-data/functional/sdk-committed-rebuild-20261024 \
  --sdk-root experiment-data/functional/sdk-source-export-20261024 \
  --dependency-root experiment-data/calibration/k6-clock-shared-dependency-20261024 \
  --go /home/igor/.local/share/arr-toolchain/go/bin/go
```

Raw roots: `functional/sdk-committed-rebuild-20261024`, `functional/sdk-source-export-20261024`, `functional/sdk-proof-verification-20261024` и `functional/sdk-proof-verification-v2-20261024`, относительно `experiment-data`. Первый verification root сохраняет промежуточный unit failure. Каталог всех файлов и SHA-256 — `experiment-data/manifests/t16-sdk-build-proof-20261024.json` и соседний `.sha256`; данные остаются локальными и исключены из Git.

Каталог повторно проверен: 669 files, 154 490 385 bytes, SHA-256 e74b8111fe25e68d1f7a668712fe24c744943b1e433f90ae23de31a8804d37cc. Дополнительный `functional/sdk-proof-review-20261024` сохраняет full/focused test logs, test sources и ограничения неудачных environment attempts. Полный Windows Python suite:386tests/3skips PASS; после последнего дополнительного archive-mode case и исправления test helper — focused24tests/1skip PASS, final Linux SDK proof tests6/0skips PASS. Финальная proof/reference/unit последовательность завершилась exit0 для всех трёх команд. Windows skips не выдаются за выполненные POSIX проверки; GitHub Linux CI проверяется отдельно на exact PR head.

Дополнение review: non-object JSON descriptor теперь возвращает FAIL вместо AttributeError; boolean schema_version отклоняется. Focused25tests/1Windows skip PASS; actual shared dependency/reference проверены повторно. Дополнительные source/test/log/command/checksum files сохранены в `functional/sdk-proof-final-review-20261024`; исходный669-file catalog не переписан. PR33 включает основной0612e63 и исправление16ef615; CI предыдущего head не заменяет проверку итогового head.

## Границы результата и продолжение

`sdk_build_verified=true` относится только к проверенной SDK build/dependency chain. Это operational evidence без доверенной подписи компилятора; source_verified/accuracy_verified/research_results/independent_backup остаются false. General run source binder и batch registration пока не используют этот scoped proof. Следующая задача — подключить готовый verifier к полной app/runner/generator source chain и explicit dependency registration, сохранив missing UNKNOWN/corrupt FAIL и late guards. Builder, producer, relay и coordinator повторно не реализовывать.

C_ref остаётся null; нормативная calibration/headroom/warmup и matched pilot ещё нужны. Generator resource brackets, effective isolation и native H2 precision не подтверждены. T15/T16/T17 остаются In Progress; независимая резервная копия отсутствует по решению автора. Main series не запускалась. Timesyncd повторно не менялся; read-only проверка показала active/enabled.
