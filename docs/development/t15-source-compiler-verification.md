# T15 — source-bound compiler audit

19.10.2026. [ADR0037](../adr/0037-source-bound-compiler-audit.md), [план](../architecture/plan-provenance-plan.md). Реализация scripts.compiler_provenance соединяет проверенный committed compiler с fresh batch audit и canonical seal. Pure CLI ADR0036 по-прежнему сама не утверждает source_verified.

## Повторение

Использовать завершённые immutable raw и существующие committed build/runner proofs из scripts.build_provenance / scripts.runner_provenance. Compiler repo должен содержать записанный commit; текущий HEAD не подставляется. Native locked SDK должен быть доступен. Создать parent output directories, но не конечные output/index/seal.

```powershell
python -m scripts.batch_verification audit --input <batch> --output <fresh-index> --compiler-build-root <build-proof-root> --compiler-runner-root <runner-proof-root> --compiler-output <fresh-compiler-capture> --compiler-repo <repo> --compiler-go <native-go>
python -m scripts.canonical_manifest seal-batch --input <batch> --run-id <br_...> --output <fresh-seal> --compiler-build-root <build-proof-root> --compiler-runner-root <runner-proof-root> --compiler-output <another-fresh-compiler-capture> --compiler-repo <repo>
```

Для nondefault E09 дополнительно --registration-evidence-root <directory-containing-selection-and-inputs>; --recorded-root <original-batch-path> только для explicit moved/cross-OS path mapping. CLI не принимает cached verification report как proof. Fail/unknown report сохраняет остальные разобранные runs. Captures из failed проверок сохраняются отдельно, положительное evidence не перезаписывается.

Actual integration checker:

```powershell
python -m tests.source_compiler_check --input <Go-fixture-export> --build-root <committed-build> --runner-root <committed-runner> --output <fresh-check-directory> --recorded-root <original-canonical-repeat-path>
python -m unittest discover -s tests -p 'test_*.py'
```

## Фактическое evidence

Committed source bdc91df33dec5d95726b7c4001aeb9db22549699, snapshot inventory SHA256 7ddfd180359a505c3ffeb7012c9512590fe61e016724def860c31d71624a5647. Native Go1.27.2 Windows/amd64 compiler SHA b8cd508a0a7aac883cd750e9e75eb306d219e726bdf1cde29009490729437fbf; runner/rebuild SHA 85dd8a9194f26c77139818f10eacb9556292f2d424b7eb6c7e91b8e3ef359ac3. Actual build/runner/rebuild evidence находится локально в tmp/t15-compiler-source-bdc91df-20261019; эти binaries и raw в Git не добавляются.

До исправления review P2 actual checker tmp/t15-source-compiler-check-red-20261019 подтвердил budget/default replay и упал на требовании pilot plan_provenance PASS при успешных compiler/reference gates. Это ожидаемый RED, не подтверждение научного пилота. Дополнительный unit test late_reference_failure сначала наблюдал ошибочный compiler PASS, затем прошёл после invalidation fix.

Окончательный actual checker tmp/t15-source-compiler-check-green-20261019 прошёл полностью: fresh immutable indices, canonical seal, corrupt isolated runner, late capture mutation/no publication и cached output rejection. Original raw inventories до/после равны. Все196 Python tests прошли (1 Windows directory-symlink privilege skip); лог tmp/t15-source-compiler-python-20261019.log. Go production code в этом milestone не менялся: последний bdc91df имеет [CI39304212006 all3 SUCCESS](https://github.com/hedw1qqq/adaptive-request-routing/actions/runs/39304212006); новый hosted bridge check выполняется отдельно после push.

| Synthetic case | Plan jobs / resolutions | compiler / plan provenance | Response SHA256 |
|---|---:|---|---|
| canonical-repeat |468 /6 |PASS / UNKNOWN (budget) |d4ca9a150a07d1617d42550d1518cf77e35dbd5e2fcdb74ea7308177dd5465ab |
| registration-default-batch |468 /0 |PASS / PASS |e18b751458e62425348fde1c83fe61842209101408c2f56d291bc9ca3ec2b3d8 |
| registration-pilot-batch |468 /0 |PASS / PASS; pilot validity UNKNOWN |a2dde7684f5d7f04eceba860514598771e80ae14bad8724e253af0e34d01717d |

Compiler capture proof SHA по порядку cases: e67bdca8a951e71e86ca0998ee2d78383c66b11f717c96ff3f62bd8c32d626ac, 83a3b05a1385d91d743fa242991ba7f59f5e13ee8b0aea512aa9aebc1c75fc41, b16f3ec110c02fee41d7e8cad28a22fa6f3c11638efaf9ddee6b95ae0b94cf4a. Proof JSON содержит independent source fingerprint, input inventory hashes и nonrecursive payload hashes. Реальные hosted outputs будут иметь собственные hashes/paths/native platform; эти локальные SHA не требование к ним.

Все три fixtures synthetic; default/pilot — canceled-before-dispatch с0executed runs, canonical-repeat содержит6synthetic assigned resolutions. Никаких измерений latency/throughput, actual pilot или main этой проверкой не создаётся. Compiler/runtime source alignment остаётся UNKNOWN на fixtures без runtime source proof; H1/H2 eligibility false. Canonical envelope должен остаться unsealed, storage-only verification не доказывает scientific readiness.

Hosted CI39307782404 выявил Linux-only ошибку unit fixture: synthetic SDK file не имел executable bit и shutil.which возвращал unavailable. На WSL воспроизведено None до chmod и найденный path после chmod(0700). Исправлен только fixture; production SDK availability check сохранён. Failure этого CI не скрывается; последующий exact commit/run проверяется отдельно.

## Остальная приёмка

Source bridge не закрывает всю T15. Совместная [retention restore/fresh audit проверка](t15-retention-verification.md) добавлена19.10: actual normal/aborted/CLI и synthetic canonical/default/pilot, затем новый source-bound replay восстановленного canonical raw. Требуются явный выбор резервируемого приватного raw storage и отдельные научные prerequisites. T17 проверяет аналитику на известных fixtures, T18 — интеграцию, T16 — реальную calibration/precision/pilot; main freeze/budget только после gates. Existing runtime/resource/precision UNKNOWN не заполнять по compiler proof.
