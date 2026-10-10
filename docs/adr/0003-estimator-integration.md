# ADR 0003 — интеграция latency estimators

10.10.2026. Статус: принято как инженерное уточнение существующих A05–A07/APIv1, до исследовательских данных. Формулы, contrasts и protocol2 не изменяются.

## Решение

Общая фраза algorithms про success `max(r_min, duration)` противоречила специальному разделу A06 «Floor r0 или r_min отсутствует» и отсутствию Min в PeakConfig. Специальный source-pinned A06 имеет приоритет: success sample равен duration, включая 0; floor относится к A05/A07. Ошибки/queue_full во всех случаях получают один FeedbackPenalty. Это не новое математическое правило, а устранение неоднозначности перед реализацией.

Состояние estimators находится в replicaState под существующим mutex. Clock захватывается один раз на Pick/Complete/реальный health transition. Общие pending/accounting и старые epochs сохраняются по ADR0002. UP сбрасывает A05/A07 в Prior, Peak в zero/uninitialized, timestamp в now. Snapshot копирует сохранённые значения без projected decay, Observe(0), новых RNG draws или изменения timestamps.

У Peak каждый score вызывается единожды для выбранного кандидата. Exploration не читает score; m=1 вне exploration читает один score. Метрика обучается только eligible completion. Библиотека не получает новые входы о workload/health probes/серверной очереди. Внешний API не расширяется.

## Проверка

T10: source traces cold idle/occupied, get→completion, immediate peaks, равные timestamps, underflow, pair/m1/exploration, snapshot invariance, errors/cancel/old epoch/reset. T11: dual-timescale traces, before-completion age, matched beta-only pair, completion order, long job/free worker и stale recovery. Public lifecycle, external consumer и Linux race обязательны. T07 закрывается после reset fixtures всех RTT-политик.
