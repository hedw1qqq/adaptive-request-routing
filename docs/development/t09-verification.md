# T09 — LIF и P2C-LIF

10.10.2026. Публичные PolicyID least_inflight и p2c_lif интегрированы в New/Pick. Общие accounting/epochs/cap/health/transport не меняются. LIF делает full scan n_i и reservoir selection равномерных ties; P2C делает два IntN вызова без возвращения, сравнивает только пару и использует отдельный tie draw. Оба резервируют выбранную replica в той же critical section. Policy не читает actual server queue.

Fixed state fixture n=[2,6,2,3]: LIF выбирает только a/c, fixed-seed tie count в заранее заданной широкой границе. N2 fixture n=[1,4]: P2C всегда выбирает a, что проверяет сравнение обоих кандидатов. Internal sampling fixture12000 pairs охватывает12 ordered pairs для N4, каждый pair различен и только UP. Distribution bands — deterministic correctness regressions, не p-value и не исследовательские результаты.

200 одновременных Pick с N2 и одинаковыми initial n дают100/100 held reservations у каждого метода; после Complete drain. m0/m1/membership/DOWN suite расширен на все четыре реализованных PolicyID. Pending из старых epochs используется так же, как в общем lifecycle, и не сбрасывается ради LIF.

Benchmarks Pick+Complete(NotSent) для N2/16/256/4096 выполняются с fake clock. Короткая проверка10 iterations подтверждает исполняемость bench harness; численные значения не принимаются как scientific overhead. По исходникам LIF O(m), P2C O(1) сверх общего accounting; в P2C нет scan/retry-loop. Надёжные timing/CPU/alloc comparisons — будущий T22/E10.

Windows tests/vet/build, полный Linux race и внешний consumer race прошли. Commit9f88546: hosted CI 38046384555 success (format/vet/tests/race/build/consumer/schemas). T10 добавит EWMA/Peak по каноническим формулам; T11 — DAE. Полного измерительного стенда и scientific results ещё нет.
