package main

import (
	"fmt"
	"github.com/hedw1qqq/adaptive-request-routing/internal/command"
	"os"
)

func main() {
	if err := command.VersionOnly("experiment", os.Args[1:], os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
