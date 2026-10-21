# T17 — independent provenance integration,21.10.2026

Реализованы optional source/compiler/registration evidence paths и late guards по [ADR0040](../adr/0040-analysis-external-provenance.md). Reuse existing verify_run/verify_batch/bind_source/compiler_guard/registration_guard; production Go, raw schemas, policies и scientific endpoints не менялись. Это provenance integration, не подтверждение H1/H2/H3 или точности часов.

## Границы

Batch descriptor принимает root/recorded_root и optional source_evidence/registration_evidence_root/compiler_evidence. Preflight проверяет весь набор до compiler writes, нормализует/copies options и запрещает пересечение fresh captures со всеми raw/proof/reference roots или другими captures. Cached reports/verdicts не входные параметры. Один и тот же source context передаётся batch audit и повторному run audit.

Успешные external claims повторно проверяются перед возвратом; после guards повторяются все raw inventories. Known supplied-proof failure блокирует primary comparison, сохраняя audits; unknown не повышается. Source/commit consistency/compiler reproduction/plan provenance/registration/exclusions остаются раздельными gates. Root source_verified и pair_identity_verified могут отражать только фактически пройденную цепочку. Pair provenance относится к имеющимся matched points, не nominal coverage. Pure numeric DTOs остаются calculators с unverified identity. Precision/fault accuracy/freeze/measurement validity и scientific conclusion не повышаются.

## Unit/full suite

7новых focused tests: cross-raw/proof/capture overlap до writes; missing proof против failed capture; cached capture/invalid options; snapshot mutable options; точное late source comparison; mixed commits/unbound PASS; zero-run/external-verdict nonproof и разделение provenance/pilot validity. Fabricated PASS objects в unit aggregation — только logic fixtures, не attestation synthetic workload.

Полный pinned Python suite: **263tests OK,1Windows skip**,59.007s; `tmp/t17-analysis-evidence-python-20261021.log`. Ранее19existing focused run/batch tests также прошли с расширенным API. Новый native Linux checker добавлен в CI. [140dd39/CI39671842144 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39671842144); CI нового milestone проверяется после push. Новые broad Go tests локально не заявляются: Go code не менялся, реальные pinned compiler rebuilds проверены ниже.

## Actual committed compiler → synthetic raw

Использованы existing committed bdc91df source/runner proofs из `tmp/t15-compiler-source-bdc91df-20261019`, fresh compiler captures и полный synthetic E01 raw из предыдущего Go/raw checker. Exact rebuilt runner SHA и full replay прошли existing verifier: **468plan jobs/4resolved requests**. App source в synthetic raw остаётся UNKNOWN, source_verified/pair_identity_verified/scientific flags=false; available_n1/n10 не получает CI.

`tests.analysis_evidence_check` проверил cached capture rejection **до audit**, isolated corrupted runner rejection **до replay** с сохранением всех4run reports и late response mutation rejection после вычисления. Исходные raw/proofs и normal compiler capture не изменены. Финальный output `tmp/t17-analysis-compiler-evidence-reviewed-20261021/analysis.json`, SHA256 `58a91fbccaac188e94067d9c2c1c6113b5ed2b1eb479157e1d3ca95d400a9d04`.

Команда для нового output directory:

```powershell
.venv/Scripts/python.exe -m tests.analysis_evidence_check --input tmp/t17-batch-analysis-final-check-20261021/E01 --build-root tmp/t15-compiler-source-bdc91df-20261019/build --runner-root tmp/t15-compiler-source-bdc91df-20261019/runner --output tmp/NEW-ANALYSIS-EVIDENCE
```

Для нового checkout prerequisite fixtures/proofs создаются CI и existing provenance/fixture commands из соответствующих evidence документов. Указанные tmp paths — локальные artifacts этой проверки, не файлы Git и не обещание их наличия в clean checkout.

## Actual retained app/generator/runner source

Existing functional run `functional_source_3hj4aebj`/commit58389f1 прочитан через analyze_run с build/binary/runner roots `tmp/t15-full-source-3hj4aebj`. Fresh source gate PASS повторно подтверждён поздним bind_source. Но generator390planned/386actual/4drops/gap0 остаётся FAIL: status=quality_invalid, measurement=null, research/H1/H2/H3=false. Source PASS не исправляет качество нагрузки.

Report `tmp/t17-analysis-source-functional-20261021.json`, SHA256 `b2ee1e57b1410bb30aee6ea1cfba3b5dcb1548ded375d8b96e1caf9c7dc66825`; финальный код заново вернул тот же report, raw inventory неизменный. Отдельно actual closed synthetic batch проверил source option forwarding:4fresh reports UNKNOWN при missing roots, одна descriptive H2 pair без scientific eligibility; `tmp/t17-analysis-source-missing-batch-20261021.json`.

## Registration/reference late guard

Existing synthetic registered pilot zero-dispatch batch `tmp/t15-bulk-compiler-race-20261019/registration-pilot-batch` проверен с independent references. Reference integrity PASS, registration/pilot validity UNKNOWN,0runs и никакого vacuous source approval. Изменение **отдельной копии** referenced raw после calculation отклонено; оригинальные batch/references hashes не изменены. Output `tmp/t17-analysis-registration-evidence-20261021/analysis.json`, SHA256 `17d938d334a9c4e27bc72d32f56c1f158d804a0607b2d6b938c8798ff15ffc30`.

## Остаток

Scientific measurement/precision/sample/freeze eligibility и независимое обоснование внешних exclusions; stabilization/censoring, immutable analysis CLI с guards после staging/fsync, V01–V12 figures и clean reproduction. T17/AC12 открыты. Новых workload/pilot/main runs не запускалось; multiday main требует отдельного бюджета.
