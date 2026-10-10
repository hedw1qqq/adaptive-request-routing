# ADR 0008 — функциональный Compose стенд перед runtime runner

10.10.2026. Scoped plan T14; protocol2/HTTP/public contracts неизменны. Docker engine доступен, но образов проекта пока нет. Цель этого шага — проверить контейнерное выполнение и Grafana provisioning на короткой synthetic fixture. Main/pilot/calibration не запускаются.

## Компоненты и контракты

Multi-stage Dockerfile собирает существующие router/replica CGO_ENABLED=0; runtime nonroot, read-only rootfs, SIGTERM и5s drain. Compose: четыре реплики, router, Prometheus, Grafana и отдельный k6 service profile. Versions из toolchain.lock; перед принятием runtime фиксируются реальные registry digests для linux/amd64. Образы загружаются без изменения чужих контейнеров.

Функциональный профиль явно задаёт run ID, seeds и CLI defaults. Нет скрытого tuning; generator plan — существующий load-plan schema. Это **не resolved scientific config**: C_ref/resources/precision/frozen phases не подтверждены. Научный resolver и validate/run/collect следуют отдельным шагом T14. Короткий functional workload не сокращает зарегистрированные main durations.

Для каждого запуска unique `-p arr-functional-<id>`, без container_name и фиксированных host ports. Exposed router/admin/replica admin/Prometheus/Grafana доступны только через127.0.0.1 и динамические ports. Внутренняя сеть: явные replica/data/admin URLs. Host Python helper владеет subprocess с аргументами, readiness HTTP timeout, load plan и новым artifacts directory; не выполняет shell interpolation. Адреса host endpoints определяет inspect/port, не угадывает.

Raw stdout router/replicas собирается через docker logs с раздельными stdout/stderr после drain; traces/health — отдельные exclusive files в owned bind directory. Ошибка/прерывание сохраняет diagnostics и invalid functional status. Cleanup сначала сверяет project labels/IDs и только затем down данного project; без global prune и удаления чужих volumes. Artifacts не удаляются. Credentials/private data не нужны: Grafana только anonymous Viewer на loopback с provisioned datasource/dashboard, не production deployment.

## Наблюдаемость, риски и проверки

Prometheus scrape router+4 replica admin metrics, datasource URL prometheus:9090. Проверить targets UP, actual samples, dashboard API import и UI rendering11 panels, raw physical/reconciliation counts и zero log losses. Histogram panels — diagnostics, не final quantiles. Clock/timeline uncertainty и precision H2 этим не измеряются.

Риски: bind permissions/nonroot→actual Linux write check; port conflicts→dynamic loopback mappings; logs mixing→separate streams; provisional images→pull+record digest; cleanup impact→owned resource validation; generator before readiness→explicit polling; early tails cut→process SIGTERM/drain before collection. Проверки: negative helper ownership/config fixtures, compose config, image build, actual bounded k6 functional run+strict schemas, Grafana UI, interruption preservation. При внешнем registry/tool failure сохранить evidence и продолжить независимую config work.

## Checklist

1. Проверить registry versions и зафиксировать image digests.
2. Добавить Dockerfile/Compose/Prometheus config с явными функциональными параметрами.
3. Написать failing tests helper ownership/stream parsing и bounded orchestration.
4. Выполнить functional run, сохранить raw/check report в ignored tmp, проверить схемы и rendering.
5. Обновить T14 evidence/status/handoff; оставить runtime научного протокола и T15 seal открытыми.

Первичные источники, проверены10.10.2026: [Compose project names](https://docs.docker.com/compose/how-tos/project-name/), [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/). API availability подтверждать фактическим запуском pinned image.
