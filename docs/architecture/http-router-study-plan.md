# План реализации дополнения P2-HTTP-1

14.12.2026 — W2 выполнен для delay. [Реплика](../adr/0070-replica-service-pause.md), [контроллер](../adr/0071-pause-controller.md), [Compose и анализ](../adr/0072-compose-pause.md). [Проверка с занятым worker и FIFO](../development/w2-verification.md) подтверждает инженерный контракт. Диагностические тройки C и допуск серии остаются отдельными задачами.

## Расписание W1

Из корня проекта запустите `python -m scripts.http_study_schedule`. Команда выводит JSON в stdout. Для проверки используйте `python -m unittest tests.test_http_study_schedule` в виртуальном окружении проекта. SHA-256 вывода с переводами строк LF на 14.12.2026 равен `cfea3be4f21584bd871d0b52a177f9672627fb201bcc5677f095e908841d58d3`.

Выполнение предполагается в порядке diagnostic, затем main после регистрации. Внутри этапа порядок задают массивы blocks и jobs. Каждая пара или тройка получает общие workload, routing и fault seeds. Первые 31 бит SHA-256 от строки `P2-HTTP-1/2/<stage>/<scenario>/<номер из двух цифр>/<stream>` определяют seed потока. Блоки сортируются по order seed. Отдельная детерминированная перестановка методов для каждого сценария и этапа использует циклические сдвиги и смену направления. Частоты каждой позиции различаются максимум на единицу. Баланс позиций сам по себе не подтверждает независимость измерений.

Проект с frozen=false даёт 12 диагностических запусков (4140 с) и 62 итоговых (21310 с). В расчёт входят прогрев 90 с, drain 5 с и cooldown 30 с на запуск. До регистрации требуются квалифицированные интенсивности, точные конфигурации воздействий и проверка источников. Идентификатор задания обозначает место в плане. При исполнении каждой попытке потребуется собственный run_id, квитанция и контрольные суммы исходных файлов.

30.11.2026, пересмотр документационного плана после PR № 50. **План, не реализация.** [ADR0069](../adr/0069-http-router-study-revision.md), [P2-HTTP-1 revision2](../experiments/http-router-amendment-v2.md). Формулы, routing API и HTTP work v1 не меняются. Исходное проектирование W2 сохранено. Реализованный контракт описан в ADR0070–0072. Оценки ниже не обещают календарных сроков.

## Что уже есть

`routing`: семь policies/variants, shared lease accounting, read-only observations, внешний consumer. `internal/router`, `internal/health`: single-attempt HTTP и единый active/passive health. `internal/replica`: bounded FIFO/workers, deterministic/mixture delay и CPU, изменение multiplier при старте job. `internal/experiment`: state timeline, native/Compose, serial batch/receipts/provenance. `analysis`: send cohorts, block bootstrap, transitions, raw-based figures. Это не надо переписывать ради названия темы.

## Зависимости и рабочие пакеты

| Пакет / T-ID | Обязательная работа | Приёмка | Зависимости |
|---|---|---|---|
| W1 / T14,T19 | Фиксированный descriptor/index revision2: диагностические12 и независимые62runs, роли G1/C-age/C-Peak/G/D, seeds/order/phases/budget | Раздельные stages и coverage; воспроизводимая арифметика бюджета; старый468/738 planner unchanged. Универсальный новый planner необязателен | Первый шаг; реальные receipt и source contracts |
| W2 / T04,T14,T18 | Pause/resume пользовательской обработки running/queued jobs, независимые health/admin | Нет успешных service completions во freeze; cancellation/resume remaining duration, exactly-once terminal, shutdown/no leaks, focused race и HTTP checks | Обязателен для C; не блокирует B/G1 и demo |
| W3 / T04,T13,T14 | Конфигурация здоровой смеси D и совместная timeline G на существующих моделях | D без скрытого fault; class seed/index до routing; G сохраняет actual ACK, rates и старую семантику multiplier | W1; локальные replica-specific long IDs отложены |
| W4 / T17 | Реальный receipt → закрытая send cohort → paired/triple table; G1 и C с разными правилами CI; G/D descriptive | Known-data fixtures, boundaries/drain/missing blocks, sensitivity, корректные95% bounds; replay сохранённого receipt | G1: W1 и существующий B. C: дополнительно контракт W2. G/D: W3. Не общая зависимость от всех сценариев |
| W5 / T16,T22 | Квалификация C3/C4, actual rate/headroom, full-call/event/source/resources | Проверки соответствуют финальной конфигурации; сохранены failures и неизвестные gates | До диагностики/main. Полный fast HTTP/lean overhead не prerequisite, пока нет соответствующего численного claim |
| W6 / T16,T19 | Диагностика отдельно, затем freeze новой независимой серии | Бюджет12 диагностических не даёт гарантии мощности; окончательные n/scenarios/metrics/order зафиксированы до main; никакого выбора по выигрышу DAE | W1/W4/W5 и необходимые W2/W3 для соответствующего сценария |
| W7 / T20,T21,T24–T28 | Независимая серия, все verdict, воспроизведение анализа, записка/demo | G1 отдельно от C-age/C-Peak, все отрицательные и неопределённые исходы, claim→raw; пять задач | Записка/demo доступны сейчас; main только после готовности и freeze соответствующих частей. Для завершения всего исследования обязательны B/C/G/D |

Приоритет — демонстрация продукта и сквозной анализ реального receipt, затем пригодность C и независимая проверка DAE. Работоспособность библиотеки не зависит от реализации всех исследовательских расширений. Полный фриз остаётся существенной обязательной работой для C: existing multiplier не заменяет его. Невозможность реализовать/квалифицировать C требует явного пересмотра исследования, а не объявления описательного пилота подтверждающим результатом.

## W2: контракты и состояние

Не добавлять `paused` в existing strict v1 JSON молча. Предлагается отдельный versioned **research-control** endpoint/schema, доступный только runner/admin сети; точный wire contract утвердить implementation ADR до кода. Work request/response и routing API остаются v1. Старый admin-state multiplier сохраняет старую семантику. Контроль содержит run/event identity, monotonically ordered freeze/resume events и idempotent ACK с actual application interval; неизвестные kinds/version отвергаются. Existing reader не должен принять новые events как protocol2 state events.

State machine: RUNNING→PAUSED→RUNNING, без restart и без сброса health/estimator. Gate сериализован с разрешением service completion: race pause vs timer expiry имеет определённую линейризационную точку. ACK freeze означает, что новые успешные service completions заблокированы; уже завершившийся до неё job не «отзывается». Running jobs сохраняют remaining service demand; queued jobs остаются в FIFO, worker slots не освобождаются. Cancel/deadline обходят gate, дают ровно один terminal и освобождают ресурс. Resume будит waiters без повторного выполнения completed jobs. Shutdown снимает waiters/закрывает их по действующему contract, не зависает на pause.

Для первого шага поддержать только delay workload: монотонный remaining-time timer и gate. CPU cooperatively paused loop имеет другую точность и цену; не объявлять её реализованной тем же timer. Не использовать process suspend: он остановит health. Сохранять service elapsed (включая pause) и active demand отдельно, чтобы freeze не выглядел выполненной CPU-работой.

## W3: воздействие и невидимость для policy

Для обязательного D использовать общий workload class из seed/index и healthy mixture без fault; не выдавать полный E11b с ×5 за здоровый контроль. Для G сочетать заранее заданные arrivals и multiplier timeline, не менять длительность уже running jobs. Фактические события/очереди доступны replica/runner/offline analysis; routing не получает класс, расписание, queue или ground-truth slots.

Отложенный replica-local burst имеет policy-dependent actual exposure. Если его добавлять, отдельно определить mapping measurement index/work_index и versioned metadata; сохранять potential/assigned/started/terminal, не выравнивать realised long counts выбором seeds. Это дополнительный контракт, не prerequisite G1/C.

## W1/W4: версия, воспроизводимость и миграция

Design ID/revision и hash хранить в отдельном фиксированном descriptor рядом с immutable run payloads. Сначала проверить фактический receipt → анализ; различие вида SDK/functional receipt не устранять подменой поля kind. Минимальный adapter должен явно принимать поддержанный формат с проверками source/time/cohort. Новая схема нужна только при появлении новых данных/семантики, например actual pause/resume. Не менять protocol_version старых raw и не превращать pilot в main.

Parser различает G1, независимые C-age/C-Peak, описательные G/D и historical H1/H2/H3. G1 требует отдельного one-sided95% расчёта; C использует two-sided95%. Старые98.333% bounds нельзя переименовать. Coverage проверяется отдельно для diagnostic и main; sample count не заменяет eligibility.

Нет миграции бизнес-данных; исторические manifests, sources и hashes неизменяемы. Новые outputs — fresh directories, source/version/hash проверяются до/после чтения. Rollback — не запускать новый descriptor, старый planner продолжает работать. PR этой ревизии содержит только Markdown, поэтому не вводит несовместимых runtime состояний.

## Риски и проверки

- Freeze race/deadlock: fake-clock/state tests, real короткий HTTP test, cancellation/shutdown и focused race; затем общий contract suite.
- Policy-dependent exposure: сохранить latent schedule и actual allocation; не выравнивать long counts постфактум.
- Выбор условий после пилота: раскрыть предшествующие наблюдения, freeze нового независимого набора; никакой корректировки по main ranking.
- Host/generator/monitoring interference: isolated fixed resources, actual rates/no drops, source provenance, monitor on/off; short test не закрывает capacity.
- Неподтверждённая метрология: full-call и fault alignment должны пройти свои gates; откладывание H2 не означает их отмены.
- Чужие changes: E10/presentation не включать автоматически; проверить отдельной веткой перед объединением. Backup/storage решить до main без выдачи local copy за независимую.

## Минимальная практическая демонстрация и HTTP-граница

Существующий адаптер обслуживает /v1/work. Обязательны явные инструкции запуска, выбранная policy, валидный запрос/ответ, видимые назначения, деградация и восстановление. Для переиспользуемости сначала рассмотреть небольшой внешний consumer второго прикладного HTTP-контракта; не переписывать ядро.

Произвольные method/path/query/headers/body и передача ответа — отдельная возможная задача. До неё определить разрешённые заголовки, ограничения тела, отмену, момент Complete, успех/ошибку, одну upstream attempt и исключения streaming/WebSocket/CONNECT. Сейчас она не реализована этой ревизией и не является обязательным предшественником измерений. Новое API/state изменение требует senior-architect и отдельного scoped implementation решения.

## Checklist перед measurement

- [ ] W1/W4: реальные receipts читаются, diagnostic/main coverage и арифметика12+62 проверены, historical protocol2 не подменён.
- [x] Для C готов и функционально проверен W2.
- [x] G/D имеют явные конфигурации и [функциональные проверки W3](../development/w3-verification.md).
- [ ] Отдельная диагностика не включена в main; профили, окна, критерии, n/seeds/order и новый source/config hash frozen.
- [ ] C3/C4/headroom/precision/resources/raw storage соответствуют final config; неизвестные gates не объявлены PASS.
- [ ] Согласованы академическая достаточность и отдельные readiness/бюджет нагрузки;12/62 — проект, не разрешение запуска.
- [ ] Все negative/failed attempts сохраняются; итог содержит раздельные G1/C-age/C-Peak verdict и описательные G/D.
