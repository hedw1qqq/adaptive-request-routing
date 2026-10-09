// Package command provides the version-only CLI surface before each runtime is integrated.
package command

import (
	"errors"
	"flag"
	"fmt"
	"io"
	"runtime"
)

func VersionOnly(name string, args []string, output io.Writer) error {
	flags := flag.NewFlagSet(name, flag.ContinueOnError)
	flags.SetOutput(output)
	version := flags.Bool("version", false, "print build and contract versions")
	if err := flags.Parse(args); err != nil {
		return err
	}
	if flags.NArg() != 0 {
		return errors.New("unexpected positional arguments")
	}
	if !*version {
		return fmt.Errorf("%s: runtime is not implemented yet; use --version", name)
	}
	_, err := fmt.Fprintf(output, "%s go=%s protocol=2 schema=1\n", name, runtime.Version())
	return err
}
