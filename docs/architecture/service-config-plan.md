# Service config projection implementation plan

> Выполнить последовательно в текущем goal по executing-plans; main разрешён objective. В конце fresh-context review всей границы. Не создавать отдельные implementer tasks.

**Goal:** фактические service startup настройки совпадают с сохранённым explicit config.
**Architecture:** pure Config startup projections → command `--config` → existing constructors; deployment flags отдельно. Startup diagnostic в stderr, public library независима.
**Tech Stack:** существующие Go packages/schema loader, net/http/runtime, Python fixtures; новых dependencies нет.
**Spec:** [ADR0020](../adr/0020-service-config-projection.md).

## Global constraints / review focus

Schema1/protocol2; ConfigFor используется только manual mode. Config mode не допускает science overrides, требует явные run/id/admin/files. Zero/uint64 сохраняются. No IO в pure projection; не исполнять initial_states/events в сервисах. GOMAXPROCS process-wide, CPU/memory остаются unverified; diagnostic не seal. Основной deadline не меняется из-за transport timeout.

## Задача 1 — pure startup и service command integration

Files: internal/experiment/service_config.go/test; config.go/Python validator/parity test; cmd/router/main.go/config_test.go; cmd/replica/main.go/config_test.go; internal/command/config.go и serve.go/test. Helpers команд применяют только после успешного strict config/flags validation, раньше files/listeners и запуска workers/health. Startup structs и hash — exact ADR API.

Ruling: не создавать отдельные command config.go с одной веткой; общий ConfigMode вынесен в internal/command, конкретная projection применяется в существующем main.go. Цена пересмотра — локальное извлечение функции без изменения contract.

- [x] RED pure projection: distinct non-defaults всех полей, uint64 max, β0/ε0/queue0/trace0, policy variants, foreign id/invalid identity/health equality, input alias isolation.
- [x] Implement projection, health strict parity; GREEN focused Go/Python.
- [x] RED command config/override/identity/files/diagnostic failure/GOMAXPROCS + configurable ServePair timeout; implement. Manual suite остаётся GREEN.
- [x] Full Go/vet/build/race/external consumer и config/Python suite; review no hidden scientific overrides or state.

## Задача 2 — actual compiled CLI / cross-language verification

Files: internal/experiment/service_config_live_test.go; tests/service_config_check.py; CI stage и evidence/status/handoff/interfaces/tasks.

- [x] Fresh opt-in compiled router/replica fixture, exact config hash и non-default DAE/workload/observation; physical raw/trace/client/drain records. Один workload attempt, no retry; cancellation joins owned children, stderr bounded и preserved. Negative config/diagnostic cases unit, actual fixture не научная серия.
- [x] Independent Python compare saved config/projections/runtime/payload/trace/boot/raw counts и hashes; negative inputs не принимаются за science. Локальный Linux race прошёл; CI exact commit проверяется после push.
- [ ] Whole-diff fresh reviewer; findings RED→GREEN; docs/Git/Issue/Project sync. T14 In Progress, далее общий Compose creator/run/collect/resources/repeats/O08/T15.

Ledger: pure/CLI RED→GREEN пройдены; Windows Go tests/vet/build, Linux all-race/external consumer и Python27tests GREEN. Actual race binaries и Python audit — [evidence](../development/t14-service-config-verification.md). Reviewer запущен read-only после полного diff. CI результат не предполагать.

Final review: два P2 (normalized URL alias поздно после artifacts, replica ID=`=` непредставим flag). RED tests воспроизвели оба, исправлено pure startup membership validation до IO; Go contracts/public library неизменны. Остальных P1/P2 reviewer не нашёл. General config loader остаётся отдельно от service startup compatibility.
