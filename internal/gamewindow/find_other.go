//go:build !windows

package gamewindow

import "errors"

var errWindowsOnly = errors.New("game window discovery is only supported on Windows")

// Find discovers the active Steam PUBG playable top-level client window.
func Find() (Target, bool, error) {
	return Target{}, false, errWindowsOnly
}

// FindState discovers the active Steam PUBG window and reports whether it is minimized.
func FindState() (State, bool, error) {
	return State{}, false, errWindowsOnly
}
