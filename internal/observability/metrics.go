package observability

import (
	"errors"
	"math"
	"net/http"
	"time"

	"github.com/hedw1qqq/adaptive-request-routing/internal/replica"
	"github.com/hedw1qqq/adaptive-request-routing/internal/router"
	"github.com/hedw1qqq/adaptive-request-routing/routing"
	"github.com/prometheus/client_golang/prometheus"
	"github.com/prometheus/client_golang/prometheus/collectors"
	"github.com/prometheus/client_golang/prometheus/promhttp"
)

type snapshotProvider interface{ Snapshot() routing.Snapshot }
type lossProvider interface {
	Dropped() uint64
	WriteErrors() uint64
}

type Metrics struct {
	Registry       *prometheus.Registry
	requests       *prometheus.CounterVec
	duration       *prometheus.HistogramVec
	attempts       *prometheus.CounterVec
	decision       prometheus.Histogram
	service, queue prometheus.Histogram
	known          map[routing.ReplicaID]bool
}

var durationBuckets = []float64{.001, .002, .005, .010, .020, .050, .100, .200, .500, 1, 2, 2.5}

func newMetrics(component string, losses lossProvider) (*Metrics, error) {
	if losses == nil {
		return nil, errors.New("missing metric loss source")
	}
	labels := prometheus.Labels{"component": component}
	m := &Metrics{Registry: prometheus.NewRegistry(), known: make(map[routing.ReplicaID]bool)}
	m.requests = prometheus.NewCounterVec(prometheus.CounterOpts{Name: "arr_requests_total", Help: "Terminal component outcomes (valid router admission; physical replica work).", ConstLabels: labels}, []string{"outcome"})
	m.duration = prometheus.NewHistogramVec(prometheus.HistogramOpts{Name: "arr_request_duration_seconds", Help: "Local component lifecycle, not client full-call/native timing.", ConstLabels: labels, Buckets: durationBuckets}, []string{"outcome"})
	metrics := []prometheus.Collector{m.requests, m.duration, collectors.NewGoCollector(), collectors.NewProcessCollector(collectors.ProcessCollectorOpts{}),
		prometheus.NewCounterFunc(prometheus.CounterOpts{Name: "arr_log_dropped_events_total", Help: "Lost raw/trace records invalidate a run.", ConstLabels: labels}, func() float64 { return float64(losses.Dropped()) }),
		prometheus.NewCounterFunc(prometheus.CounterOpts{Name: "arr_log_write_errors_total", Help: "Failed JSONL writes invalidate a run.", ConstLabels: labels}, func() float64 { return float64(losses.WriteErrors()) }),
	}
	for _, metric := range metrics {
		if err := m.Registry.Register(metric); err != nil {
			return nil, err
		}
	}
	return m, nil
}

func NewRouterMetrics(source snapshotProvider, recorder *Recorder) (*Metrics, error) {
	if source == nil || recorder == nil {
		return nil, errors.New("missing router metric source")
	}
	m, err := newMetrics("router", recorder)
	if err != nil {
		return nil, err
	}
	for _, r := range source.Snapshot().Replicas {
		m.known[r.ID] = true
	}
	m.attempts = prometheus.NewCounterVec(prometheus.CounterOpts{Name: "arr_upstream_attempts_total", Help: "One-attempt HTTP data sends.", ConstLabels: prometheus.Labels{"component": "router"}}, []string{"replica"})
	for id := range m.known {
		m.attempts.WithLabelValues(string(id))
	}
	m.decision = prometheus.NewHistogram(prometheus.HistogramOpts{Name: "arr_policy_decision_seconds", Help: "Routing computation/accounting span; mutex wait excluded.", Buckets: []float64{1e-7, 5e-7, 1e-6, 5e-6, 1e-5, 5e-5, 1e-4, 5e-4, .001, .005, .01, .1}})
	metrics := []prometheus.Collector{m.attempts, m.decision, routerGaugeCollector(source),
		prometheus.NewCounterFunc(prometheus.CounterOpts{Name: "arr_age_active_decisions_total", Help: "Pair decisions with an active age term; terminal receipts, including no_age counterfactual."}, func() float64 { return float64(recorder.AgeActive()) }),
		prometheus.NewCounterFunc(prometheus.CounterOpts{Name: "arr_age_changes_winner_total", Help: "Same-pair/coin with-age vs no-age disagreement, excluding exploration/m1."}, func() float64 { return float64(recorder.AgeChangesWinner()) }),
		prometheus.NewGaugeFunc(prometheus.GaugeOpts{Name: "arr_first_age_change_seconds", Help: "Earliest disagreement decision offset; NaN if absent."}, func() float64 {
			value, ok := recorder.FirstAgeChange()
			if !ok {
				return math.NaN()
			}
			return value.Seconds()
		}),
	}
	for _, metric := range metrics {
		if err = m.Registry.Register(metric); err != nil {
			return nil, err
		}
	}
	return m, nil
}

func NewReplicaMetrics(pool *replica.Pool, id routing.ReplicaID, losses lossProvider) (*Metrics, error) {
	if pool == nil || id == "" {
		return nil, errors.New("missing replica metric source")
	}
	m, err := newMetrics("replica", losses)
	if err != nil {
		return nil, err
	}
	labels := prometheus.Labels{"component": "replica", "replica": string(id)}
	m.service = prometheus.NewHistogram(prometheus.HistogramOpts{Name: "arr_replica_service_duration_seconds", Help: "Physical worker service interval.", ConstLabels: labels, Buckets: durationBuckets})
	m.queue = prometheus.NewHistogram(prometheus.HistogramOpts{Name: "arr_replica_queue_duration_seconds", Help: "Admission to worker start, including dispatch.", ConstLabels: labels, Buckets: durationBuckets})
	collector := newGaugeCollector("replica", []string{"arr_replica_inflight", "arr_replica_available", "arr_replica_queue_depth", "arr_replica_executing"}, func() []gaugeRow {
		s := pool.Snapshot()
		available := 0.0
		if s.Ready {
			available = 1
		}
		return []gaugeRow{{id, []float64{float64(s.Assigned + s.Queued), available, float64(s.Queued), float64(s.Executing)}}}
	})
	for _, metric := range []prometheus.Collector{m.service, m.queue, collector} {
		if err = m.Registry.Register(metric); err != nil {
			return nil, err
		}
	}
	return m, nil
}

func outcomeLabel(value string) string {
	switch value {
	case "success", "upstream_failure", "queue_full", "transport_error", "deadline", "client_cancel", "invalid_response", "not_sent", "router_overload", "no_healthy", "invalid_request", "request_too_large", "unavailable", "upstream_5xx", "internal_error":
		return value
	default:
		return "internal_error"
	}
}
func (m *Metrics) RecordRouter(e router.Terminal) {
	label := outcomeLabel(string(e.Outcome.Kind))
	if e.CompleteError != nil {
		label = "internal_error"
	}
	m.requests.WithLabelValues(label).Inc()
	if d := e.TerminalAt.Sub(e.StartedAt); !e.StartedAt.IsZero() && d >= 0 {
		m.duration.WithLabelValues(label).Observe(d.Seconds())
	}
	if e.Outcome.Attempted && m.known[e.ReplicaID] {
		m.attempts.WithLabelValues(string(e.ReplicaID)).Inc()
	}
	if e.Reserved {
		m.decision.Observe(e.Decision.ComputeDuration.Seconds())
	}
}
func (m *Metrics) RecordReplica(e replica.Event) {
	label := outcomeLabel(e.Outcome)
	m.requests.WithLabelValues(label).Inc()
	if e.EndOffsetNS >= e.AdmitOffsetNS {
		m.duration.WithLabelValues(label).Observe(float64(e.EndOffsetNS-e.AdmitOffsetNS) / 1e9)
	}
	if e.ServiceDurationNS != nil {
		m.service.Observe(float64(*e.ServiceDurationNS) / 1e9)
	}
	if e.QueueDurationNS != nil {
		m.queue.Observe(float64(*e.QueueDurationNS) / 1e9)
	}
}
func (m *Metrics) Handler() http.Handler {
	return promhttp.HandlerFor(m.Registry, promhttp.HandlerOpts{MaxRequestsInFlight: 1, Timeout: time.Second})
}

type gaugeRow struct {
	id     routing.ReplicaID
	values []float64
}
type gaugeCollector struct {
	descs    []*prometheus.Desc
	snapshot func() []gaugeRow
}

func newGaugeCollector(component string, names []string, snapshot func() []gaugeRow) *gaugeCollector {
	c := &gaugeCollector{snapshot: snapshot}
	for _, name := range names {
		c.descs = append(c.descs, prometheus.NewDesc(name, "Read-only component snapshot.", []string{"replica"}, prometheus.Labels{"component": component}))
	}
	return c
}
func routerGaugeCollector(source snapshotProvider) *gaugeCollector {
	return newGaugeCollector("router", []string{"arr_replica_inflight", "arr_replica_oldest_pending_seconds", "arr_replica_available"}, func() []gaugeRow {
		s := source.Snapshot()
		rows := make([]gaugeRow, 0, len(s.Replicas))
		for _, r := range s.Replicas {
			available := 0.0
			if r.Available {
				available = 1
			}
			rows = append(rows, gaugeRow{r.ID, []float64{float64(r.Inflight), r.OldestAge.Seconds(), available}})
		}
		return rows
	})
}
func (c *gaugeCollector) Describe(out chan<- *prometheus.Desc) {
	for _, d := range c.descs {
		out <- d
	}
}
func (c *gaugeCollector) Collect(out chan<- prometheus.Metric) {
	for _, row := range c.snapshot() {
		for i, d := range c.descs {
			metric, err := prometheus.NewConstMetric(d, prometheus.GaugeValue, row.values[i], string(row.id))
			if err != nil {
				out <- prometheus.NewInvalidMetric(d, err)
			} else {
				out <- metric
			}
		}
	}
}
