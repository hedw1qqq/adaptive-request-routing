ARG GO_IMAGE
ARG RUNTIME_IMAGE
FROM ${GO_IMAGE} AS builder
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY routing ./routing
COPY internal ./internal
COPY cmd ./cmd
COPY schemas ./schemas
RUN CGO_ENABLED=0 go build -trimpath -o /out/router ./cmd/router && \
    CGO_ENABLED=0 go build -trimpath -o /out/replica ./cmd/replica && \
    CGO_ENABLED=0 go build -trimpath -o /out/clock-relay ./cmd/clock-relay

FROM ${RUNTIME_IMAGE}
COPY --from=builder /out/router /router
COPY --from=builder /out/replica /replica
COPY --from=builder /out/clock-relay /clock-relay
USER 65532:65532
WORKDIR /data
ENTRYPOINT ["/router"]
