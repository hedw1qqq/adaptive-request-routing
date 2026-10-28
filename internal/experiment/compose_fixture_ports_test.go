package experiment

import (
	"errors"
	"net"
	"testing"
)

// This helper is only for live fixtures; Docker binds after it returns.
func composeFixturePorts(count int, listen func(string, string) (net.Listener, error)) ([]uint16, error) {
	ports := make([]uint16, count)
	var held []net.Listener
	defer func() {
		for _, listener := range held {
			_ = listener.Close()
		}
	}()
	for i := range ports {
		listener, err := listen("tcp", "127.0.0.1:0")
		if err != nil {
			return nil, err
		}
		held = append(held, listener)
		ports[i] = uint16(listener.Addr().(*net.TCPAddr).Port)
	}
	return ports, nil
}

type reusableFixtureListener struct {
	port int
	held map[int]bool
}

func (l *reusableFixtureListener) Accept() (net.Conn, error) { return nil, net.ErrClosed }
func (l *reusableFixtureListener) Addr() net.Addr {
	return &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1), Port: l.port}
}
func (l *reusableFixtureListener) Close() error { delete(l.held, l.port); return nil }

func TestComposeFixturePortsPreventImmediateKernelReuse(t *testing.T) {
	held := map[int]bool{}
	ports, err := composeFixturePorts(9, func(network, address string) (net.Listener, error) {
		if network != "tcp" || address != "127.0.0.1:0" {
			t.Fatal(network, address)
		}
		port := 15000
		for held[port] {
			port++
		}
		held[port] = true
		return &reusableFixtureListener{port, held}, nil
	})
	if err != nil || len(held) != 0 {
		t.Fatal(err, held)
	}
	seen := map[uint16]bool{}
	for _, port := range ports {
		if seen[port] {
			t.Fatal("fixture reselected a released port", ports)
		}
		seen[port] = true
	}
	c, options := deploymentFixture(t)
	options.ReplicaAdminPorts = ports[:4]
	options.RouterPort, options.RouterAdminPort, options.ClockPort, options.PrometheusPort, options.GrafanaPort = ports[4], ports[5], ports[6], ports[7], ports[8]
	if _, err := BuildComposeDeployment(c, "fixture_ports", options); err != nil {
		t.Fatal(err)
	}
}

func TestComposeFixturePortsClosePartialReservationsOnFailure(t *testing.T) {
	held := map[int]bool{}
	want := errors.New("listen failed")
	calls := 0
	ports, err := composeFixturePorts(9, func(_, _ string) (net.Listener, error) {
		calls++
		if calls == 3 {
			return nil, want
		}
		port := 15000 + calls
		held[port] = true
		return &reusableFixtureListener{port, held}, nil
	})
	if !errors.Is(err, want) || ports != nil || len(held) != 0 {
		t.Fatal(ports, err, held)
	}
}
