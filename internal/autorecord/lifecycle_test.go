package autorecord

import (
	"context"
	"errors"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestControllerOverlappingStartedSplits(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("match1-overlap", nil)
	h.queueWorker("match2-overlap", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1", Mode: "duo", Map: "Sanhok"})
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m2", Mode: "solo", Map: "Vikendi"})
	h.waitForSaved(t, 1)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m2", Mode: "solo", Map: "Vikendi"})
	h.waitForSaved(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if got := len(listMP4s(t, filepath.Join(h.root, "matches"))); got != 2 {
		t.Fatalf("expected 2 matches after split, got %d", got)
	}
}

func TestControllerTransientFindMissPreservesSegment(t *testing.T) {
	h := newHarness(t)
	h.queueWorker("continuous-video", nil)
	var polls atomic.Int32
	deps := h.deps(time.Second)
	deps.findState = func() (gamewindow.State, bool, error) {
		n := polls.Add(1)
		if n == 3 || n >= 6 {
			return gamewindow.State{}, false, nil
		}
		return gamewindow.State{Target: h.target}, true, nil
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root}, deps)
	}()
	h.waitForSaved(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if h.workerCount() != 1 || len(listMP4s(t, filepath.Join(h.root, "sessions"))) != 1 {
		t.Fatalf("expected 1 worker and 1 session, got workers=%d", h.workerCount())
	}
}

func TestControllerWorkerFailureDiscardsAndBacksOff(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("corrupt-partial", &workerError{class: "exit", code: 2, hasCode: true})
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.workerAt(0).finish(&workerError{class: "exit", code: 2, hasCode: true})
	time.Sleep(60 * time.Millisecond)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if got := h.workerCount(); got != 1 {
		t.Fatalf("expected backoff to prevent spinning, got %d workers", got)
	}
	if len(listMP4s(t, filepath.Join(h.root, "sessions"))) != 0 ||
		len(listMP4s(t, filepath.Join(h.root, ".kybg", "stage"))) != 0 ||
		len(listExt(t, filepath.Join(h.root, ".kybg", "leases"), ".lock")) != 0 {
		t.Fatalf("failed worker output and lease must be abandoned")
	}
}

func TestControllerStaleKeysAndBatchEvents(t *testing.T) {
	h := newHarness(t)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "stale-on-startup", Mode: "solo", Map: "Erangel"})
	h.queueWorker("batch-m1", nil)
	h.queueWorker("batch-m2", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	time.Sleep(30 * time.Millisecond)
	h.setTarget(true)
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "stale-on-startup"})
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1", Mode: "solo", Map: "Erangel"})
	h.pushEvents(
		matchsignal.Event{Kind: matchsignal.Ended, Key: "m1", Mode: "solo", Map: "Erangel"},
		matchsignal.Event{Kind: matchsignal.Started, Key: "m2", Mode: "duo", Map: "Miramar"},
	)
	h.waitForSaved(t, 1)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m2", Mode: "duo", Map: "Miramar"})
	h.waitForSaved(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if got := len(listMP4s(t, filepath.Join(h.root, "matches"))); got != 2 {
		t.Fatalf("expected 2 matches from batch transition, got %d", got)
	}
}

type stubLibrary struct {
	mu        sync.Mutex
	stageDir  string
	maintains atomic.Int32
	allocs    atomic.Int32
	abandons  atomic.Int32
	keptCalls []string
	noSpace   atomic.Bool
	pubErr    error
}

func newStubLibrary(t *testing.T) *stubLibrary {
	t.Helper()
	return &stubLibrary{stageDir: t.TempDir()}
}

func (l *stubLibrary) Allocate(time.Time) (string, error) {
	n := l.allocs.Add(1)
	return filepath.Join(l.stageDir, "stage-"+string(rune('0'+n))+".mp4"), nil
}
func (l *stubLibrary) Publish(string, recordinglibrary.Info) (string, error) {
	if l.pubErr != nil {
		return "", l.pubErr
	}
	return filepath.Join(l.stageDir, "published.mp4"), nil
}
func (l *stubLibrary) Abandon(string) error { l.abandons.Add(1); return nil }
func (l *stubLibrary) Close() error         { return nil }
func (l *stubLibrary) Maintain() error {
	l.maintains.Add(1)
	if l.noSpace.Load() {
		return recordinglibrary.ErrNoSpace
	}
	return nil
}
func (l *stubLibrary) MaintainKeeping(path string) error {
	l.mu.Lock()
	l.keptCalls = append(l.keptCalls, path)
	l.mu.Unlock()
	l.maintains.Add(1)
	if l.noSpace.Load() {
		return recordinglibrary.ErrNoSpace
	}
	return nil
}

func TestControllerPeriodicMaintainAndNoSpace(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	lib := newStubLibrary(t)
	lib.noSpace.Store(true)
	deps := h.deps(15 * time.Millisecond)
	deps.openLibrary = func(recordinglibrary.Options) (libraryHandle, error) { return lib, nil }
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root}, deps)
	}()
	time.Sleep(60 * time.Millisecond)
	if lib.allocs.Load() != 0 {
		t.Fatalf("expected no allocations while ErrNoSpace, got %d", lib.allocs.Load())
	}
	lib.noSpace.Store(false)
	h.waitForWorkers(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if lib.maintains.Load() < 3 {
		t.Fatalf("expected periodic Maintain calls, got %d", lib.maintains.Load())
	}
}

func TestControllerShutdownWithContent(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("buffered-content", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if sessions := listMP4s(t, filepath.Join(h.root, "sessions")); len(sessions) != 1 {
		t.Fatalf("expected 1 saved session on shutdown, got %d", len(sessions))
	}
}

func TestControllerUnknownModeAndServiceUnavailable(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.setPollError(errors.New("signal service unavailable"))
	h.queueWorker("session-video", nil)
	h.queueWorker("unknown-mode-match", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.setTarget(false)
	h.workerAt(0).finish(nil)
	h.waitForSaved(t, 1)
	h.setPollError(nil)
	h.setTarget(true)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m-unk"}, matchsignal.Event{Kind: matchsignal.Ended, Key: "m-unk"})
	h.waitForSaved(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if len(listMP4s(t, filepath.Join(h.root, "sessions"))) != 1 || len(listMP4s(t, filepath.Join(h.root, "matches"))) != 1 {
		t.Fatalf("expected 1 session and 1 match")
	}
}

func TestStderrMarkerWriterExactAndBounded(t *testing.T) {
	cases := []struct {
		name string
		feed []string
		want bool
	}{
		{"exact lf", []string{"private debug detail\n", "Game audio was interrupted\n", "more private\n"}, true},
		{"exact crlf", []string{"Game audio was interrupted\r\n"}, true},
		{"exact no trailing newline", []string{"noise\nGame audio was interrupted"}, true},
		{"extra suffix rejected", []string{"Game audio was interrupted extra\n"}, false},
		{"extra prefix rejected", []string{"warn: Game audio was interrupted\n"}, false},
		{"overflow line then exact", []string{strings.Repeat("x", 200) + "\n", "Game audio was interrupted\n"}, true},
		{"only private lines", []string{"secret path", "another\n"}, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			var w stderrMarkerWriter
			for _, chunk := range tc.feed {
				_, _ = w.Write([]byte(chunk))
			}
			if got := w.matched(); got != tc.want {
				t.Fatalf("matched() = %v, want %v", got, tc.want)
			}
		})
	}
}

func TestControllerAudioInterruptedStillPublishesAndWarns(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("video-without-audio", errAudioInterrupted)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m-audio", Mode: "solo", Map: "Erangel"})
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m-audio", Mode: "solo", Map: "Erangel"})
	saved := h.waitForSaved(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if len(listMP4s(t, filepath.Join(h.root, "matches"))) != 1 {
		t.Fatalf("expected audio-interrupted clean export to be published")
	}
	if saved[0].Latest == "" || !strings.Contains(saved[0].Detail, "game audio was interrupted") {
		t.Fatalf("expected saved path plus audio warning, got %+v", saved[0])
	}
}
