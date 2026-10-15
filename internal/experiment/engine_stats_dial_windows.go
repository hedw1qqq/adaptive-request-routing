//go:build windows

package experiment

import (
	"context"
	winio "github.com/Microsoft/go-winio"
	"net"
)

func dialEngineStats(ctx context.Context, network, address string) (net.Conn, error) {
	if network != "npipe" {
		return nil, ErrDockerOwnership
	}
	return winio.DialPipeContext(ctx, address)
}
