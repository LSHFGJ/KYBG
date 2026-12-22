package autorecord

import (
	"context"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
)

func waitForStatus(t *testing.T, ch <-chan Status, match func(Status) bool) {
	t.Helper()
	deadline := time.After(2 * time.Second)
	for {
		select {
		case st := <-ch:
			if match(st) {
				return
			}
		case <-deadline:
			t.Fatalf("timed out waiting for expected status")
		}
	}
}

func isMatchStatus(s Status, state string) bool {
	return s.State == state && s.Match && s.Map == "Baltic_Main" && s.Mode == "Squad"
}

func TestControllerReportsStructuredGameStatus(t *testing.T) {
	h := newHarness(t)
	h.queueWorker("seg", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	waitForStatus(t, h.statusCh, func(s Status) bool { return s.Game == GameNotRunning })
	h.setTargetState(gamewindow.Target{HWND: 1, PID: 100}, true, true)
	waitForStatus(t, h.statusCh, func(s Status) bool { return s.Game == GameMinimized })
	h.setTargetState(gamewindow.Target{HWND: 1, PID: 100}, true, false)
	h.waitForWorkers(t, 1)
	waitForStatus(t, h.statusCh, func(s Status) bool { return s.State == stateRecording && s.Game == GameLobby && !s.Match })
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1", Mode: "Squad", Map: "Baltic_Main"})
	waitForStatus(t, h.statusCh, func(s Status) bool { return s.Game == GameInMatch && isMatchStatus(s, stateRecording) })
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m1", Mode: "Squad", Map: "Baltic_Main"})
	waitForStatus(t, h.statusCh, func(s Status) bool { return isMatchStatus(s, stateSaved) })
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
}
