package autorecord

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
)

func TestControllerRealNoSpaceResumesAfterExternalDelete(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("0123456789abcdef", nil)
	h.queueWorker("resumed-data", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		cfg := Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos", MaxBytes: 10}
		done <- runController(ctx, cfg, h.deps(20*time.Millisecond))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1", Mode: "solo", Map: "Erangel"})
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m1", Mode: "solo", Map: "Erangel"})
	saved := h.waitForSaved(t, 1)
	time.Sleep(80 * time.Millisecond)
	if h.workerCount() != 1 {
		t.Fatalf("expected pause after real ErrNoSpace, got %d workers", h.workerCount())
	}
	if err := os.Remove(saved[0].Latest); err != nil {
		t.Fatal(err)
	}
	h.waitForWorkers(t, 2)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
}

func TestControllerPendingMatchClearedWhenIdentityUnproven(t *testing.T) {
	h := newHarness(t)
	h.setTargetState(gamewindow.Target{HWND: 1, PID: 100}, true, false)
	h.queueWorker("part1", nil)
	h.queueWorker("new-pid-session", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1", Mode: "solo", Map: "Erangel"})
	time.Sleep(30 * time.Millisecond)
	h.setTargetState(gamewindow.Target{}, false, false)
	h.workerAt(0).finish(nil)
	h.waitForSaved(t, 1)
	h.setTargetState(gamewindow.Target{HWND: 2, PID: 200}, true, false)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m1", Mode: "solo", Map: "Erangel"})
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if matches := listMP4s(t, filepath.Join(h.root, "matches")); len(matches) != 1 {
		t.Fatalf("expected only original match, got %d matches", len(matches))
	}
	if sessions := listMP4s(t, filepath.Join(h.root, "sessions")); len(sessions) != 1 {
		t.Fatalf("expected new PID segment saved as session, got %d", len(sessions))
	}
}
