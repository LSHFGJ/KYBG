package calibration

import "errors"

const targetGameProcess = "TslGame.exe"

var (
	// ErrGameRunning indicates calibration is blocked because PUBG is active.
	ErrGameRunning = errors.New("calibration blocked: TslGame.exe is running")
	// ErrNoProcessDetector indicates Guard was constructed without a detector.
	ErrNoProcessDetector = errors.New("calibration blocked: process detector is nil")
)

// ProcessDetector reports whether a named OS process is currently running.
type ProcessDetector interface {
	IsProcessRunning(name string) (bool, error)
}

// Guard enforces the offline-only safety lock before any calibration step runs.
type Guard struct {
	detector ProcessDetector
}

// NewGuard creates a safety Guard backed by the given ProcessDetector.
func NewGuard(detector ProcessDetector) *Guard {
	return &Guard{detector: detector}
}

// EnsureSafe verifies that TslGame.exe is not running, failing closed on error.
func (g *Guard) EnsureSafe() error {
	if g == nil || g.detector == nil {
		return ErrNoProcessDetector
	}
	running, err := g.detector.IsProcessRunning(targetGameProcess)
	if err != nil {
		return err
	}
	if running {
		return ErrGameRunning
	}
	return nil
}

// RunProtected executes fn only if EnsureSafe succeeds.
func (g *Guard) RunProtected(fn func() error) error {
	if err := g.EnsureSafe(); err != nil {
		return err
	}
	if fn == nil {
		return ErrInvalidInput
	}
	return fn()
}
