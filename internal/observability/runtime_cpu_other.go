//go:build !linux

package observability

func processCPUSeconds() (*float64, error) { return nil, errRuntimeValue }
