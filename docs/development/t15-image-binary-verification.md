# T15 — проверка бинарников сохранённого image

13.10.2026. Contract и bounds — [ADR0025](../adr/0025-image-binary-provenance.md). Это инженерный compiler metadata capture, не экспериментальный результат. Исходный build описан в [предыдущем evidence](t15-build-provenance-verification.md).

## Повторение

Из checkout с pinned Python и Go decoder, explicit Docker context и existing committed build evidence:

```powershell
.venv/Scripts/python.exe -m scripts.image_binary_provenance --build-evidence tmp/t15-source-v2-parent-yf8tm_fh/evidence --output tmp/NEW-binary-evidence --context desktop-linux
.venv/Scripts/python.exe -m unittest tests.test_image_binary_provenance tests.test_observed_run_check
.venv/Scripts/python.exe -m unittest discover -s tests -p 'test_*.py'
```

Output обязан отсутствовать. Docker image inspect/save read-only; ни один сохранённый ELF не исполняется. `go version -m -json` декодирует actual bytes. Для нового checkout сначала выполнить committed snapshot/build по ADR0024; приведённые tmp paths относятся к текущему приватному host и не входят в Git.

## Actual evidence

Исправленный capture: `tmp/t15-binary-v2-parent-z73xulni/evidence/binary-provenance.json`, source commit `4f73618a1059ee74c0331f0c9c9cc0f50959f64e`.

| Identity | Значение |
|---|---|
| Inspected image | `sha256:8a171ccdcd0b260fda4a30a9ce61f04287a6545ef93dea8fa30596347847130e` |
| Selected runtime manifest | `sha256:48eeef56453baae2008cdd3db4766f61310bfe028af6550f69cffae22686df47` |
| Selected config | `sha256:158555c57ebd933d9b02121635740eceff9e30371feb701959d21fd4f28b30cd` |
| Export SHA256 | `be9816d89a543531e62d1ac23d0dfcb9a348cb244a77d00b07f2e4b4df041bcc` |

16 layers, expanded aggregate46169088bytes. Image ID — nested OCI index digest; config digest отличается. Проверяется выбранный linux/amd64 runtime graph. Attestation branches не подтверждены. Archive bytes могут различаться между exports из-за tar metadata; их идентичность не обещается.

| Binary | Bytes | SHA256 | Observed GoVersion |
|---|---:|---|---|
| router | 16300619 | `7f0a49439746d102381a0d9433e3895ac7efed642b6100867cb666045a103c16` | go1.27.2 |
| replica | 15495389 | `4f10d81ed957c1e728c4b74b3765865663cdb60e6f9b3e6eaff20fe4bd5c8a93` | go1.27.2 |
| clock-relay | 11185688 | `70d113be47ef9ca34c3d9fc7330d5bfc7c6f96a4939eee4c9a6781c923c34839` | go1.27.2 |

Все10payload hashes независимо сопоставлены с сохранёнными bytes. Compiler flag true относится к version/settings/module identity трёх ELF. Source/run/runtime/resource/precision/H1/H2/attestation остаются false; старый build proof не изменён. Run image binding и canonical manifest ещё обязательны.

## Проверки и CI граница

Fresh binary-boundary review выявил pre-budget materialization повторяющихся layers (P1) и config=[] с uncontrolled AttributeError (P2). Sequential layer reads и shape validation исправлены с негативными tests RED→GREEN. Focused10tests прошли на Windows Python3.12.1 и Linux Python3.10.12; full Python93tests прошли перед фиксацией. Новый hosted CI дополнительно декодирует ELF из image, собранного из exact CI commit; его итог проверяется отдельно после push.

Предыдущий CI38416134259/b514ee8 завершился failure. General verifier выявил functional run `br_75f61ec73053a3ce96441526f8bedcef`: planned390/actual375/dropped15/gap0, generator.fail с arrival_accounting_or_drops; остальные implemented observed gates pass. Raw/scientific flags не изменяются. `tests.observed_run_check` позволяет CI проверить correct quality-invalid rejection только при exact reason, drops>0, gap≤1, coherent counts и остальных обязательных gates. Это не превращает такой run в пригодные научные данные. Независимый review oracle не нашёл P1/P2; 37negative probes отклонены. Production `scripts.verify_run` не менялся; T16 generator capacity calibration остаётся необходимой.

T15 In Progress до source/run/runtime binding, canonical manifest, general native/batch verification и immutable index. T14 не закрывается только по этому capture.

## Hosted format correction

CI38420728743/fdefe14: Go и schemas SUCCESS, container-functional FAILURE в binary capture `export root does not identify inspected image`. Build завершился и сохранил image `sha256:a9ee08da68023a360e79b4c1ebd5142b1be173b3bd19e38af7954f4f08167bd8`; raw hosted archive здесь недоступен, config identity первопричина ещё требует hosted проверки. Synthetic OCI export с inspected config digest воспроизвёл этот отказ. Исправление допускает единственный export root только при final selected config digest==image ID; wrong ID по-прежнему rejected. Focused11tests Windows/Linux и full94Python PASS. Новый CI проверяет actual формат; старый failure сохраняется.
