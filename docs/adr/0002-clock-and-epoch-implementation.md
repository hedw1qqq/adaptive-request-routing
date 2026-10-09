# ADR 0002 — native precision reference и живые старые epochs

Дата: 09.10.2026. Статус: принято в рамках явного поручения исследовать два открытых инженерных вопроса до их реализации. До pilot/main данных. Формула DAE и primary contrasts/windows/thresholds не изменяются; protocol2/APIv1 сохраняются.

## H2: контекст и решение

Предыдущий gate δ_native≤min(0.05ms,.005·pilot Peak native p99) использовал удобный промышленный ориентир, но Peak не является компаратором H2. Если его p99 больше matched pair, относительная погрешность H2 могла оказаться выше заявленной. Варианты: сохранить Peak; использовать no_age; использовать меньшую p99 двух реальных методов. Выбран последний — симметричный и более строгий.

Gate: δ_native≤min(0.05ms,.005·min(q99_native_DAE,pilot,q99_native_noage,pilot)) на E01 α=.5. Для каждой политики reference = минимальная positive finite per-run p99 среди трёх валидных pilot blocks 1001–1003. Отсутствующий timing/успехи, неположительная p99 или неподтверждённый bound → measurement-limited. Peak остаётся diagnostic, не устанавливает gate. Conservative ratio в каждом main block остаётся (q_DAE+δ)/(q_noage−δ), поэтому pilot reference не заменяет проверку реальных знаменателей.

Это корректировка инженерного допуска измерителя, разрешённая отдельным вопросом автора; не новый статистический endpoint и не изменение математической семантики алгоритма. Conversion/clock evidence и worst-case fixtures обязательны T13/T16/T17. Достигнутая точность пока не заявляется.

## Epoch: контекст и решение

Текущие algorithms/interfaces уже определяют n и oldest age по **всем живым leases**, включая старые epochs. Варианты: удалить старые reservations; оставить n, исключить old age; сохранить оба до Complete. Выбран третий, без изменения существующей формулы.

Epoch — граница доверия к feedback/health, не свидетельство физического завершения. Смена readyz не отменяет старую upstream работу: она может удерживать worker/connection или ждать cleanup. Удаление pending скрывало бы обязательства и нарушало admission/drain. Исключение age создавало бы другой вариант алгоритма и требовало отдельного протокола.

DOWN/UP меняют epoch; UP reset estimators. Старый lease продолжает участвовать в n/A до Complete, освобождается ровно один раз, но Eligible=false и не обновляет новый estimator/passive health. При действительно перезапущенном процессе старый transport должен завершиться terminal error/cancel через HTTP adapter; библиотека не угадывает это по health state.

Риск: старый долгий lease может отталкивать трафик от восстановленной здоровой реплики. Это известное ограничение age, показываемое negative fixture и timeline, а не молча исправляемое изменением формулы. Peak cold occupied penalty аналогично видит old n после reset.

## Проверка и область изменения

T06: live old lease → DOWN→UP → n/A сохранены; late Complete освобождает и не обучает; cap/Close всё ещё учитывают обязательство. T10/T11: reset плюс old pending, clock ошибки, долгий запрос при свободных workers. T07: stale receipt/probe epoch не меняют streak. Изменяются metrics/statistical-analysis и ссылки handoff/decision index; public API остаётся прежним.
