# ADR0038 — свежие raw inputs для primary analysis

Принято21.10.2026; protocol2/API1 не меняются. Развивает analysis-plan и ADR0013/0034. Это слой T17 перед объединением целых batch attempts, а не новый scientific verifier.

Дополнение [ADR0040](0040-analysis-external-provenance.md): optional source_evidence и late binding реализованы; ограничение source_verified=false ниже описывает базовый режим без external proof. Scientific eligibility по-прежнему не подтверждается.

`analysis.run_inputs.analyze_run(root, max_events=200000, max_files=10000, max_bytes=1GiB)` заново вызывает verify_run и читает только hash-bound payloads через RunReader. Cached reports не принимаются. До/после вычислений сравниваются полные inventories и fingerprint свежего verifier. IO/budget/mutation failure не публикует результат; quality-invalid run возвращает report/reasons и null calculations. Raw не изменяются. На этом этапе нет external source evidence inputs, source_verified всегда false.

Полнота для описательного расчёта: integrity/execution/configuration/events/generator/physical/timeline PASS; completed owned Compose receipt. Другие definite FAIL также запрещают расчёт. Единственное исключение — clock_binding FAIL из-за отсутствующего producer-binding.json: E01 client-clock calculation допустим, но fault windows недоступны. Присутствующий противоречивый binding не считается legacy missing. Unknown source/runtime/resources/precision/measurement-completion остаются blockers, не превращаются в PASS. Unknown core gate запрещает расчёт, даже если streams можно прочитать.

Measurement cohort определяется send offsets из полной terminal stream только после глобального generator A=C и zero-drops audit. Planned count короткого окна не восстанавливается. Сохраняются full-call/native quantiles, errors/SLO и отдельные success-sample blocked/connecting/TLS quantiles в исходных float ms. Любое missing timing делает соответствующий diagnostic quantile null, без subset и суммы перекрывающихся фаз.

Для E01 primary window — весь300s measurement. Для E05a — первый state event в60s replica-4 multiplier5, recovery в180s multiplier1; exact config/timeline join обязателен. Номинальный t0 — середина фактического send/ACK interval, не planned offset. Пусть L/U — проверенные conditional bounds scenario origin в host monotonic domain, M=L+(U−L)//2, W=warmup. Для applied row с offsets a/b относительно estimated measurement origin:

- nominal=W+(a+b)//2;
- conditional_left=W+a+M−U;
- conditional_right=W+b+M−L.

Это перенос интервала через две системы отсчёта при допущениях ADR0013. UTC используются только для identity join row.origin_utc==binding.estimated_measurement_origin_utc, не для вычитания часов. Никакого сложения anchor_uncertainty и conditional width как доказанной accuracy. Clock error bound остаётся null. Все5s/60s окна должны целиком находиться в measurement и до conditional earliest recovery; иначе affected primary calculation null, без clamping или planned fallback.

H1/H3 сохраняют все3 варианта t0, каждый nominal и quantization role treatment/comparator; роли берутся из actual algorithm/variant. Эти варианты — входы будущего paired whole-block driver, не независимые наблюдения. H2 conservative ratio не рассчитывается с придуманной δ. Research/H1/H2/H3 eligibility false; pair/job/source/freeze identity этот слой не аттестует.

Проверки: actual Go resolver→полные synthetic raw→fresh verify_run→known cohorts/windows; missing/contradictory binding, foreign timeline origin, drops, partial execution, unknown physical tail, late mutation и budgets; actual retained functional raw с неизменным inventory. Следующий слой выбирает целую observed attempt, сохраняет invalid/not-started/external-invalid slots, проверяет canonical pair metadata и объединяет обязательные sensitivity analyses. До него T17/AC12 не закрыты.
