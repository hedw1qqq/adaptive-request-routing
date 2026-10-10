package observability

import (
	"bytes"
	"context"
	"fmt"
	"net/http/httptest"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/contracts"
	"github.com/hedw1qqq/adaptive-request-routing/internal/eventlog"
	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
)

func TestRouterMetricsCountsLabelsAndSnapshotInvariance(t *testing.T) {
	var raw bytes.Buffer
	recorder, err := NewRecorder(RecorderConfig{RunID: "r", StartedAt: time.Now(), FeedbackPenalty: time.Second, BufferCapacity: 8}, &raw, nil)
	if err != nil {
		t.Fatal(err)
	}
	clock := &modelClock{}
	policyConfig := routing.DefaultConfig(routing.P2CPeakEWMA)
	policyConfig.Peak.Epsilon = 0
	b, err := routing.New(policyConfig, []routing.Replica{{ID: "a", InitiallyAvailable: true}}, routing.Options{Clock: clock})
	if err != nil {
		t.Fatal(err)
	}
	learned, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	clock.nanos.Add(int64(10 * time.Millisecond))
	if _, err = b.Complete(learned, routing.Outcome{Attempted: true, Kind: routing.Success}); err != nil {
		t.Fatal(err)
	}
	pending, err := b.Pick()
	if err != nil {
		t.Fatal(err)
	}
	clock.nanos.Add(int64(5 * time.Second))
	metrics, err := NewRouterMetrics(b, recorder)
	if err != nil {
		t.Fatal(err)
	}
	event := router.Terminal{RequestID: "never_a_metric_label", ReplicaID: "a", Reserved: true, Outcome: routing.Outcome{Attempted: true, Kind: routing.Success}, StartedAt: time.Now(), TerminalAt: time.Now().Add(time.Millisecond)}
	metrics.RecordRouter(event)
	metrics.RecordRouter(event)
	before := b.Snapshot()
	families, err := metrics.Registry.Gather()
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, family := range families {
		if family.GetName() == "arr_requests_total" {
			if len(family.Metric) != 1 || family.Metric[0].GetCounter().GetValue() != 2 {
				t.Fatal(family)
			}
			found = true
		}
	}
	if !found || !reflect.DeepEqual(before, b.Snapshot()) {
		t.Fatal("missing count or destructive scrape")
	}
	response := httptest.NewRecorder()
	metrics.Handler().ServeHTTP(response, httptest.NewRequest("GET", "/metrics", nil))
	if response.Code != 200 || strings.Contains(response.Body.String(), event.RequestID) {
		t.Fatal("metric label leak", response.Code)
	}
	if !strings.Contains(response.Body.String(), "arr_replica_inflight") || !strings.Contains(response.Body.String(), "go_goroutines") {
		t.Fatal("missing gauges/Go resource metrics")
	}
	if _, err = b.Complete(pending, routing.Outcome{Kind: routing.NotSent}); err != nil {
		t.Fatal(err)
	}
	if err = b.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if err = recorder.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
}

func TestReplicaMetricCountsAndPhysicalQueueService(t *testing.T) {
	var raw bytes.Buffer
	writer, err := eventlog.New[replica.Event](&raw, 4)
	if err != nil {
		t.Fatal(err)
	}
	var metrics *Metrics
	pool, err := replica.New(replica.Config{ID: "a", RunID: "r", Workers: 1, QueueCapacity: 0, Workload: replica.Workload{Profile: "delay", Distribution: "deterministic", Mean: time.Millisecond, Short: time.Millisecond, Long: time.Millisecond, ResponseBytes: 1}}, replica.Options{OnTerminal: func(e replica.Event) { writer.Submit(e); metrics.RecordReplica(e) }})
	if err != nil {
		t.Fatal(err)
	}
	metrics, err = NewReplicaMetrics(pool, "a", writer)
	if err != nil {
		t.Fatal(err)
	}
	for i := 0; i < 2; i++ {
		_, err = pool.Do(context.Background(), contracts.WorkRequest{SchemaVersion: 1, RunID: "r", RequestID: fmt.Sprintf("r:%d", i), WorkIndex: uint64(i), WorkClass: "short"})
		if err != nil {
			t.Fatal(err)
		}
	}
	if err = pool.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	if err = writer.Close(context.Background()); err != nil {
		t.Fatal(err)
	}
	families, err := metrics.Registry.Gather()
	if err != nil {
		t.Fatal(err)
	}
	found := 0
	for _, f := range families {
		switch f.GetName() {
		case "arr_requests_total":
			if f.Metric[0].GetCounter().GetValue() != 2 {
				t.Fatal(f)
			}
			found++
		case "arr_replica_service_duration_seconds", "arr_replica_queue_duration_seconds":
			if f.Metric[0].GetHistogram().GetSampleCount() != 2 {
				t.Fatal(f)
			}
			found++
		}
	}
	if found != 3 {
		t.Fatal("missing replica metric families", found)
	}
}
