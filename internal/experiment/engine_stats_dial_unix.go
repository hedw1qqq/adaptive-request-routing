//go:build !windows

package experiment

import (
	"context"
	"net"
)

func dialEngineStats(ctx context.Context, network, address string) (net.Conn, error) {
	if network != "unix" {
		return nil, ErrDockerOwnership
	}
	return (&net.Dialer{}).DialContext(ctx, "unix", address)
}
