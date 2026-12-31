package calibration

import (
	"errors"
	"fmt"
)

// PUBGProcessName is the executable name blocked during calibration runs.
const PUBGProcessName = "TslGame.exe"

var (
	// ErrGameRunning is returned when PUBG is running and calibration must stay blocked.
	ErrGameRunning = errors.New("calibration: blocked while TslGame.exe is running")
	// ErrSafetyUnavailable is returned when process inspection fails or is unconfigured.
	ErrSafetyUnavailable = errors.New("calibration: process safety detector unavailable")
)

// ProcessDetector reports whether a process with the given executable name is running.
type ProcessDetector interface {
	IsProcessRunning(name string) (bool, error)
}

// Guard enforces a fail-closed check ensuring TslGame.exe is not running.
type Guard struct {
	detector ProcessDetector
}

// NewGuard constructs a Guard using the supplied ProcessDetector.
func NewGuard(detector ProcessDetector) *Guard {
	return &Guard{detector: detector}
}

// NewDefaultGuard constructs a Guard backed by the platform system detector.
func NewDefaultGuard() *Guard {
	return NewGuard(NewSystemProcessDetector())
}

// EnsureSafe returns nil only when the detector confirms TslGame.exe is not running.
// It fails closed if the guard or detector is nil, or if detection returns an error.
func (g *Guard) EnsureSafe() error {
	if g == nil || g.detector == nil {
		return ErrSafetyUnavailable
	}
	running, err := g.detector.IsProcessRunning(PUBGProcessName)
	if err != nil {
		return fmt.Errorf("%w: %w", ErrSafetyUnavailable, err)
	}
	if running {
		return ErrGameRunning
	}
	return nil
}

// RunProtected executes fn only after EnsureSafe succeeds.
func (g *Guard) RunProtected(fn func() error) error {
	if err := g.EnsureSafe(); err != nil {
		return err
	}
	if fn == nil {
		return nil
	}
	return fn()
}
