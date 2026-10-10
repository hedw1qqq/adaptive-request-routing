ARG GO_IMAGE
ARG RUNTIME_IMAGE
FROM ${GO_IMAGE} AS builder
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY routing ./routing
COPY internal ./internal
COPY cmd ./cmd
RUN CGO_ENABLED=0 go build -trimpath -o /out/router ./cmd/router && \
    CGO_ENABLED=0 go build -trimpath -o /out/replica ./cmd/replica

FROM ${RUNTIME_IMAGE}
COPY --from=builder /out/router /router
COPY --from=builder /out/replica /replica
USER 65532:65532
WORKDIR /data
ENTRYPOINT ["/router"]
