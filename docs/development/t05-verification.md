# T05 — один HTTP attempt

10.10.2026. `internal/router` над public Pick/Complete; request validation до reserve, один общий HTTP/1.1 Transport, ограниченное полное чтение ответа, Complete до client write. Не пересылаются idempotency/cookie/auth headers, GetBody=nil; RoundTrip не следует redirect. URLs/config копируются при New. Health сериализация T07 не требует второго policy API.

Проверки: success, queue_full503, injected500, unavailable503, wrong IDs/result/unknown keys, oversized/malformed body, redirect307, read/reset error, headers/body deadline, client cancellation и физический client disconnect. Cap1 и all-down не посылают upstream. Отмена после reserve до RoundTrip получает Complete(NotSent,false). Истёкший deadline до attempt даёт 504 без обучения. Библиотечные Pick/Complete работают при заблокированном чтении body. Ошибка downstream Write не удерживает lease.

Physical replay fixture: первая POST success устанавливает persistent connection; второй POST на той же connection принудительно закрывается без ответа. Upstream принял ровно два запроса за два вызова; второй завершился502, повтор отсутствует. Pinned Go1.27.2 transport.go shouldRetryRequest/request.go isReplayable локально проверены: nonempty POST/GetBody=nil не допускает rewind/replay.

В contracts найден и исправлен случай дополнительного WORK_INDEX/WorkClass: encoding/json иначе принимает case-insensitive aliases. Regression сначала воспроизведён, затем точные schema keys проверяются перед decode. Null/duplicate/unknown/trailing protections сохраняются.

Проверены Windows `go test ./...`, `go vet ./...`, `go build ./...`; Linux race всего проекта и focused race после последнего deadline fix. Два самостоятельных Linux binary: router→replica success, admin fail_probability1→500, ровно два physical replica events, SIGTERM обоих процессов с успешным drain. Ответы проходят work-response/error-response schemas v1. Эти запросы — functional proof, не исследовательские измерения. Hosted CI указывается в Issue/PROJECT_STATUS после проверки conclusion.

Ограничения: RR/Random пока единственные integrated policies; active/passive health, router JSONL, metrics, Compose и runner ещё отсутствуют. Delay payload проверяется точно (x×response_bytes). CPU проверяется как 16 lowercase hex; строгая семантика checksum с captured multiplier должна быть проверена offline и не передаётся policy. Shared transport параметризуется одинаково для всех policies. HTTP server read/write timeout3s является техническим пределом CLI MVP; resolved экспериментальный профиль согласует его с deadlines в T14.
