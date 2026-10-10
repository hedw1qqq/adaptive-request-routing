# T08 — Round Robin и Random

10.10.2026. Реализации вошли в T06 как минимальный selection path; T08 добавляет отдельные policy acceptance tests поверх публичного API. Общий HTTP/health path не зависит от PolicyID. CLI использует round_robin/random, исследовательские IDs A01/A02 остаются в protocol config; преобразование выполняется будущим runner.

RR: exact sequence a,b,c,d повторяется; 13 requests дают 4/3/3/3. Random: два независимых экземпляра seed2024 воспроизводят10000 последовательных draws; дополнительные Snapshot одного экземпляра не меняют их. Fixed-seed distribution fixture требует каждый count между2250 и2750; p-value и performance gate отсутствуют. Проверены m0/m1, DOWN, восстановление и изменение порядка healthy pool у обеих policies. После всех draws inflight0.

Focused Windows tests и Linux routing race прошли; CLI Random startup проверен отдельным тестом. Фактический hosted CI/commit фиксируется в PROJECT_STATUS/Issue. Статистика этих fixtures не является результатом исследования. Fairness RR при changing membership не обещается; exact initial order и fairness относятся к фиксированному H.

T09 добавит Least In-Flight и P2C-LIF. T10/T11 добавят latency policies и estimators, после чего общий contract suite должен покрывать все PolicyID. T12–T18 ещё должны обеспечить полный измерительный MVP и Compose integration.
