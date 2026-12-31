package calibration

import (
	"errors"
	"testing"
)

type fakeDetector struct {
	running bool
	err     error
	seen    string
}

func (f *fakeDetector) IsProcessRunning(name string) (bool, error) {
	f.seen = name
	return f.running, f.err
}

func TestGuardFailClosedAndAllow(t *testing.T) {
	var nilGuard *Guard
	if err := nilGuard.EnsureSafe(); !errors.Is(err, ErrSafetyUnavailable) {
		t.Fatalf("nil guard should fail closed, got %v", err)
	}
	if err := NewGuard(nil).EnsureSafe(); !errors.Is(err, ErrSafetyUnavailable) {
		t.Fatalf("nil detector should fail closed, got %v", err)
	}

	errBoom := errors.New("snapshot failed")
	detErr := &fakeDetector{err: errBoom}
	if err := NewGuard(detErr).EnsureSafe(); !errors.Is(err, ErrSafetyUnavailable) || !errors.Is(err, errBoom) {
		t.Fatalf("detector error should fail closed with wrapped error, got %v", err)
	}

	ran := false
	detRunning := &fakeDetector{running: true}
	err := NewGuard(detRunning).RunProtected(func() error {
		ran = true
		return nil
	})
	if !errors.Is(err, ErrGameRunning) || ran || detRunning.seen != PUBGProcessName {
		t.Fatalf("expected ErrGameRunning without executing fn; err=%v ran=%v seen=%q", err, ran, detRunning.seen)
	}

	detSafe := &fakeDetector{running: false}
	err = NewGuard(detSafe).RunProtected(func() error {
		ran = true
		return nil
	})
	if err != nil || !ran {
		t.Fatalf("expected protected fn to run when safe; err=%v ran=%v", err, ran)
	}
}

func TestDefaultPlatformSystemStubs(t *testing.T) {
	if err := NewDefaultGuard().EnsureSafe(); err != nil {
		t.Fatalf("default guard on test host should succeed: %v", err)
	}
	audit := InspectSystemMouse()
	if audit.Supported {
		// Only reachable if running tests on Windows.
		return
	}
	if audit.DefaultINIPath != "" || audit.INIExists {
		t.Fatalf("unexpected non-Windows mouse audit: %+v", audit)
	}
}
