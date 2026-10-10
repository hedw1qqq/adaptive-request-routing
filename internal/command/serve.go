package command

import (
	"context"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"time"
)

// ServePair binds both surfaces before starting either. Control-plane listeners
// are independent from dataplane handlers; shutdown never holds workload locks.
func ServePair(ctx context.Context, dataAddress, adminAddress string, data, admin http.Handler, log io.Writer) error {
	dataListener, err := net.Listen("tcp", dataAddress)
	if err != nil {
		return err
	}
	defer dataListener.Close()
	adminListener, err := net.Listen("tcp", adminAddress)
	if err != nil {
		return err
	}
	defer adminListener.Close()
	newServer := func(handler http.Handler) *http.Server {
		return &http.Server{Handler: handler, ReadHeaderTimeout: 2 * time.Second, ReadTimeout: 3 * time.Second, WriteTimeout: 3 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 16384}
	}
	dataServer, adminServer := newServer(data), newServer(admin)
	results := make(chan error, 2)
	go func() { results <- dataServer.Serve(dataListener) }()
	go func() { results <- adminServer.Serve(adminListener) }()
	_, _ = fmt.Fprintf(log, "listening data=%s admin=%s\n", dataListener.Addr(), adminListener.Addr())
	select {
	case <-ctx.Done():
	case err = <-results:
		if errors.Is(err, http.ErrServerClosed) {
			err = nil
		}
	}
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	for _, server := range []*http.Server{dataServer, adminServer} {
		if stopErr := server.Shutdown(shutdownCtx); stopErr != nil {
			err = errors.Join(err, stopErr)
		}
		_ = server.Close()
	}
	return err
}
