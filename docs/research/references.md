# Проверенная библиография и границы проверки

Дата обращения ко всем источникам: **09.10.2026**. Проверены страницы первоисточников, перечисленные ниже; для R02, R03, R05 прочитаны также доступные текстовые представления PDF. Динамические страницы `latest` не являются закреплённой версией программного обеспечения. Перед реализацией Sol сохраняет версию используемого продукта и ссылку на соответствующую документацию. Здесь нет обещания совместимости с будущими выпусками.

## R01

Jeffrey Dean, Luiz André Barroso. **The Tail at Scale**. Communications of the ACM, 56, 2013, pp. 74–80. [Страница авторской организации](https://research.google/pubs/the-tail-at-scale/). Проверены название, авторы, год и аннотация. Основание для обсуждения tail latency; численные результаты статьи не переносятся на стенд.

## R02

Michael Mitzenmacher, Andréa W. Richa, Ramesh Sitaraman. **The Power of Two Random Choices: A Survey of Techniques and Results**. Handbook of Randomized Computing, vol. 1, pp. 255–312, 2001. [Авторский PDF](https://www.eecs.harvard.edu/~michaelm/postscripts/handbook2001.pdf), [авторский список публикаций](https://www.eecs.harvard.edu/~michaelm/ListByYear.html). Проверены авторы, заголовок, вводная модель balls-and-bins и запись главы в списке автора. Теоретические оценки относятся к оговорённым моделям, а не к произвольному HTTP-сервису.

## R03

Lalith Suresh, Marco Canini, Stefan Schmid, Anja Feldmann. **C3: Cutting Tail Latency in Cloud Data Stores via Adaptive Replica Selection**. NSDI 2015, pp. 513–527. [Публикация USENIX](https://www.usenix.org/conference/nsdi15/technical-sessions/presentation/suresh), [PDF](https://www.usenix.org/system/files/conference/nsdi15/nsdi15-paper-suresh.pdf). Проверены библиография и описание replica ranking / distributed rate control. Контекст — Cassandra и распределённые клиенты; это не готовая спецификация нашего маршрутизатора.

## R04

Wanchun Jiang, Liyuan Fang, Haiming Xie, Xiangqian Zhou, Jianxin Wang. **Tars: Timeliness-aware Adaptive Replica Selection for Key-Value Stores**. arXiv:1702.08172v1, 2017. [Препринт](https://arxiv.org/abs/1702.08172v1). Проверены авторы, дата и аннотация. Страница сообщает о подаче в ICDCS 2017, а не подтверждает принятие. Утверждения о качестве основаны на симуляциях авторов; статус рецензируемой публикации здесь не заявляется.

## R05

Bartek Wydrowski, Robert Kleinberg, Stephen M. Rumble, Aaron Archer. **Load is not what you should balance: Introducing Prequal**. NSDI 2024. [PDF USENIX](https://www.usenix.org/system/files/nsdi24-wydrowski.pdf), [страница Google Research](https://research.google/pubs/load-is-not-what-you-should-balance-introducing-prequal/). Проверены авторы, год, механизм HCL и asynchronous probing. Это сильный аналог, но его полная репликация не включена в обязательную реализацию.

## R06

Finagle contributors. **Clients — Load Balancing**. [Официальная документация](https://twitter.github.io/finagle/guide/Clients.html#load-balancing). Проверены разделы P2C Least Loaded и Peak EWMA. Дополнительно проверены [PeakEwma.scala](https://github.com/twitter/finagle/blob/ca472deb355c7d3b8d7eb077223991e8c8f4ad8b/finagle-core/src/main/scala/com/twitter/finagle/loadbalancer/PeakEwma.scala) и [Ema.scala](https://github.com/twitter/finagle/blob/ca472deb355c7d3b8d7eb077223991e8c8f4ad8b/finagle-core/src/main/scala/com/twitter/finagle/util/Ema.scala), закреплённый commit ca472deb355c7d3b8d7eb077223991e8c8f4ad8b. A06 воспроизводит scalar metric: zero/cold state, immediate peak, observe(0) при решающем чтении. HTTP lifetime, error mapping, health, общий timestamp решения и ε — адаптации стенда; вся Finagle не воспроизводится.

## R07

Envoy contributors. **Supported load balancers**. [Официальная документация](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/load_balancing/load_balancers). Проверены equal-weight least-request/P2C, weighted least-request и client-side WRR. Не приравнивать имя least-request к полному сканированию всех реплик.

## R08

F5 / NGINX. **HTTP Load Balancing**. [Официальное руководство](https://docs.nginx.com/nginx/admin-guide/load-balancer/http-load-balancer/). Проверены описания RR, least connections, least time, random two и slow start. Разграничение доступности функций по редакциям меняется; в проекте оно не используется как условие выбора инструмента.

## R09

Grafana Labs. **Open and closed models**. [Документация k6](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/). Проверено отличие arrival-rate от closed-loop. Источник обосновывает выбор модели поступлений, но не гарантирует отсутствие всех искажений генератора.

## R10

Grafana Labs. **Dropped iterations**. [Документация k6](https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/dropped-iterations/). Проверены смысл метрики и причины нехватки VU. Пропущенные итерации нельзя засчитывать как отправленные HTTP-запросы.

## R11

Prometheus authors. **Histograms and summaries**. [Официальная документация](https://prometheus.io/docs/practices/histograms/). Проверены агрегация и приближённость квантилей из гистограмм. В проекте первичные квантили рассчитываются из событий отдельных запросов, dashboard-гистограммы служат диагностике.

## R12

Tomas Kalibera, Richard E. Jones. **Rigorous Benchmarking in Reasonable Time**. ISMM 2013. [Репозиторий University of Kent](https://kar.kent.ac.uk/33611/), [DOI](https://doi.org/10.1145/2464157.2464160). Проверены библиография, аннотация и наличие исправленной авторской версии. Основание учитывать уровни вариации и интервалы эффекта; конкретный план bootstrap в ВКР — проектное решение.

## R13

Yi Lu, Qiaomin Xie, Gabriel Kliot, Alan Geller, James R. Larus, Albert Greenberg. **Join-Idle-Queue: A novel load balancing algorithm for dynamically scalable web services**. Performance Evaluation, 68(11), 2011, pp. 1056–1071. [Издатель](https://www.sciencedirect.com/science/article/pii/S0166531611001064), [авторский PDF Microsoft Research](https://www.microsoft.com/en-us/research/wp-content/uploads/2011/10/idleq.pdf). Проверены название, журнал, год, аннотация; метод включён в контекст, не в экспериментальную реализацию.

## R14

Yuanming Ren, Siyuan Sheng, Zhang Cao, Yongkun Li, Patrick P. C. Lee. **Holistic and Automated Task Scheduling for Distributed LSM-tree-based Storage**. FAST 2026, pp. 203–219. [USENIX](https://www.usenix.org/conference/fast26/presentation/ren). Проверены библиография и аннотация HATS. Используется только для обозначения актуального направления: совместное управление чтением и compaction. Детальные алгоритмические утверждения по этой работе не делаются.

## R15

Envoy contributors. **Outlier detection**. [Официальная документация](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier). Проверено разделение passive/active health и локальных/серверных ошибок. Конкретные пороги нашего health manager — собственное проектное решение.

## R16

Grafana Labs. **Response; Metrics reference**. [Response timings](https://grafana.com/docs/k6/latest/javascript-api/k6-http/response/), [HTTP metrics](https://grafana.com/docs/k6/latest/using-k6/metrics/reference/). Проверено: duration=sending+waiting+receiving, без первоначального DNS/connection; стандартные HTTP metric timestamps относятся к завершению. Отсюда отдельный client-call interval и cohort по send timestamp. Повторно проверено: Response.timings.duration — float ms и сумма sending/waiting/receiving. Protocol 2 использует его для H2 отдельно от полного Date.now() call interval для SLO. Реальная точность и monotonic source выбранной версии подлежат T13/T16 gate; API с float не гарантирует точность.

## R17

Tim Hellemans, Benny Van Houdt. **Improved Load Balancing in Large Scale Systems Using Attained Service Time Reporting**. IEEE/ACM Transactions on Networking, 30(1), 2022, pp. 341–353; online 14.09.2021. DOI: 10.1109/TNET.2021.3110186. [Издатель](https://ieeexplore.ieee.org/document/9537603/), [авторский препринт v2](https://arxiv.org/html/2011.08250v2). Проверены библиография и разделы SQ(d)-RTB/RE, LAS(d), LEW(d). Работа использует полученное обслуживание текущей задачи и очередь; наш reservation age включает ожидание/transport. Точного тождества DAE не установлено; новый приоритет age-aware routing не заявляется.

## Как выполнен поиск

Запросы: `Prequal probing to queue length load balancing NSDI 2024`; `Finagle Peak EWMA load balancing aperture C3 adaptive replica selection paper`; `C3 adaptive replica selection`; `load balancing adaptive replica selection 2025 2026`; `Rigorous benchmarking in reasonable time`; `Join-Idle-Queue distributed load balancing`.

Начальный поиск выполнен SearXNG. После деградации поисковых движков использован доступный веб-поиск. Публичные HTML сначала читались через Webclaw; после повторных отказов использованы другие доступные средства чтения. Бинарный ответ PDF не считался извлечённым текстом. Сводка длинной страницы Finagle оказалась слишком общей; выводы проверены по её исходному тексту.

Отбор: первичные научные публикации, авторские препринты с обозначением статуса и официальная документация. Исключены рекламные сравнения без метода и непроверенные численные обещания. Это целевой обзор, не исчерпывающий systematic review. Поиск не доказывает отсутствие похожей комбинации эвристик. Перед финальной защитой повторить поиск работ, вышедших после этой даты.
Дополнительный поиск при аудите: load balancing attained service time / age of outstanding requests. Близкий R17 включён в protocol 2; отсутствие точного совпадения всей формулы не доказывает новизну.
