//go:build !windows

package autorecord

import (
	"context"
	"errors"
)

var errWindowsOnly = errors.New("autorecord: automatic recording is only supported on Windows")

// Run executes the automatic PUBG recording lifecycle on supported Windows hosts.
func Run(_ context.Context, config Config, notify func(Status)) error {
	if notify != nil {
		notify(Status{State: stateError, Detail: "Automatic recording requires Windows"})
	}
	return errWindowsOnly
}
