# Фактическое состояние проекта

Дата:09.10.2026. **Документационная ревизия после аудита завершает проектирование protocol2; программная реализация и эксперименты не выполнялись.** Public/HTTP/schema contracts имеют версию1, это не номер исследовательского протокола.

## Подготовлено

- Source-pinned Peak scalar metric, cold/decay/Get/Snapshot semantics и явные адаптации стенда.
- Matched H1/H2 DAE/no_age; отдельное full-policy H3 DAE/Peak; точные окна, guards и разные client timing intervals.
- Hellemans–Van Houdt R17 и честная граница предполагаемого вклада.
- Default-only матрица S1–S7:468 runs при n10 или738 при n20; pilot/calibration/E10/T25 отдельно.
- Публичный routing API, ownership/Close/errors и external consumer acceptance AC15.
- [ADR0001](docs/adr/0001-audit-revision.md), согласованный handoff, задачи T01–T28 и критерии приёмки.

## GitHub

[adaptive-request-routing](https://github.com/hedw1qqq/adaptive-request-routing) — приватный репозиторий, main/origin. По поручению автора создан приватный [Project №5](https://github.com/users/hedw1qqq/projects/5), связанный с репозиторием; этапы M0–M7, приоритет и сложность. Существующие28 Issues синхронизированы с tasks.md, все открыты и включены в Project со статусом Todo;112 значений полей сверены. Итог проверки remote/Issues/Project и документации — [documentation-audit](docs/development/documentation-audit.md); ссылки задач — [github-tracking](docs/development/github-tracking.md).

## Не выполнено

Код Go/Python/k6, runtime schemas/configs, CI, контейнеры, unit/race/performance tests, calibration/precision validation и научные эксперименты. Все T01–T28 открыты. Эффективность/новизна DAE не доказаны. Согласование нормативов кафедры не получено автоматически. Source review и проверка Markdown не заменяют программные gates.

## Следующий шаг

После отдельного поручения на реализацию — T01 по [HANDOFF](HANDOFF_TO_SOL.md), затем T02/T03/T06. O01–O05 и O07 требуют фактических host/toolchain/pilot/storage данных; O06 Project access закрыт созданием проекта. Freeze T19 запрещён без соответствующих measurement/sample gates.
