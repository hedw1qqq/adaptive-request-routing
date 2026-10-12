package experiment

import (
	"errors"
	"net"
	"sync"
)

// ReserveComposePorts holds distinct loopback ports together. The caller must
// release immediately before deployment; an ensuing bind race is a run failure.
func ReserveComposePorts(count int) ([]uint16, func() error, error) {
	if count < 6 || count > 133 {
		return nil, nil, ErrComposeDeployment
	}
	var listeners []net.Listener
	var once sync.Once
	var closeErr error
	release := func() error {
		once.Do(func() {
			for _, l := range listeners {
				closeErr = errors.Join(closeErr, l.Close())
			}
		})
		return closeErr
	}
	ports := make([]uint16, 0, count)
	for range count {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			return nil, nil, errors.Join(err, release())
		}
		listeners = append(listeners, l)
		ports = append(ports, uint16(l.Addr().(*net.TCPAddr).Port))
	}
	return ports, release, nil
}
