package autorecord

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func listExt(t *testing.T, dir, ext string) []string {
	t.Helper()
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	var out []string
	for _, entry := range entries {
		if !entry.IsDir() && filepath.Ext(entry.Name()) == ext {
			out = append(out, filepath.Join(dir, entry.Name()))
		}
	}
	return out
}

func TestControllerSplitOnUnexpectedSuccessRetainsMatchLabel(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("part1-before-profile-switch", nil)
	h.queueWorker("part2-after-profile-switch", nil)
	h.queueWorker("", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1", Mode: "squad-fpp", Map: "Erangel"})
	time.Sleep(30 * time.Millisecond)
	h.workerAt(0).finish(nil)
	h.waitForSaved(t, 1)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m1", Mode: "squad-fpp", Map: "Erangel"})
	h.waitForSaved(t, 1)
	h.waitForWorkers(t, 3)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if matches := listMP4s(t, filepath.Join(h.root, "matches")); len(matches) != 2 {
		t.Fatalf("expected 2 match parts, got %d", len(matches))
	}
}

func TestControllerTrailingStartedAndLateEndedLabels(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("lobby-part", nil)
	h.queueWorker("trailing-match-part", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m-trailing"})
	h.workerAt(0).finish(nil)
	h.waitForSaved(t, 1)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m-trailing", Mode: "duo", Map: "Sanhok"})
	saved := h.waitForSaved(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if !strings.Contains(saved[0].Detail, "Sanhok") || !strings.Contains(saved[0].Detail, "duo") {
		t.Fatalf("expected late Ended labels in detail, got %q", saved[0].Detail)
	}
}

func TestControllerStartupLiveMatchAndMinimizedRules(t *testing.T) {
	h := newHarness(t)
	h.setTargetState(h.target, true, true)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "live-start", Mode: "solo", Map: "Erangel"})
	h.queueWorker("live-match-video", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	time.Sleep(50 * time.Millisecond)
	if h.workerCount() != 0 {
		t.Fatalf("must not start worker while minimized, got %d", h.workerCount())
	}
	h.setTargetState(h.target, true, false)
	h.waitForWorkers(t, 1)
	h.setTargetState(h.target, true, true)
	time.Sleep(50 * time.Millisecond)
	if h.workerCount() != 1 {
		t.Fatalf("must preserve existing worker when minimized, got %d", h.workerCount())
	}
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "live-start", Mode: "solo", Map: "Erangel"})
	h.waitForSaved(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if matches := listMP4s(t, filepath.Join(h.root, "matches")); len(matches) != 1 {
		t.Fatalf("expected 1 match preserved across minimized startup and active minimize, got %d", len(matches))
	}
}

func TestControllerWedgedWorkerKilledAndNotPublished(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWedgedWorker("incomplete-wedged-data")
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1"})
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m1"})
	time.Sleep(200 * time.Millisecond)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if !h.workerAt(0).killed.Load() {
		t.Fatalf("expected wedged worker to be killed after stopTimeout")
	}
	if len(listMP4s(t, filepath.Join(h.root, "matches"))) != 0 || len(listMP4s(t, filepath.Join(h.root, ".kybg", "stage"))) != 0 {
		t.Fatalf("incomplete wedged output must be abandoned and never published")
	}
}

func TestControllerAbandonAndTransientPublishPreserve(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	lib := newStubLibrary(t)
	lib.pubErr = errors.New("transient publish error")
	deps := h.deps(time.Second)
	deps.openLibrary = func(recordinglibrary.Options) (libraryHandle, error) { return lib, nil }
	deps.statFile = func(string) (os.FileInfo, error) {
		f, _ := os.Stat(h.root)
		return fakeFileInfo{FileInfo: f, size: 64}, nil
	}
	h.queueWorker("completed-data", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root}, deps)
	}()
	h.waitForWorkers(t, 1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if lib.abandons.Load() != 0 {
		t.Fatalf("must not abandon recoverable stage on transient publish error, got %d", lib.abandons.Load())
	}
}

func TestControllerNoSpaceReevaluatesWithoutLoop(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	lib := newStubLibrary(t)
	deps := h.deps(20 * time.Millisecond)
	deps.openLibrary = func(recordinglibrary.Options) (libraryHandle, error) { return lib, nil }
	deps.statFile = func(string) (os.FileInfo, error) {
		f, _ := os.Stat(h.root)
		return fakeFileInfo{FileInfo: f, size: 64}, nil
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, deps)
	}()
	h.waitForWorkers(t, 1)
	lib.noSpace.Store(true)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1"}, matchsignal.Event{Kind: matchsignal.Ended, Key: "m1"})
	h.waitForSaved(t, 1)
	time.Sleep(80 * time.Millisecond)
	if h.workerCount() != 1 {
		t.Fatalf("expected pause after MaintainKeeping ErrNoSpace, got %d workers", h.workerCount())
	}
	lib.noSpace.Store(false)
	h.waitForWorkers(t, 2)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	lib.mu.Lock()
	keptCount := len(lib.keptCalls)
	lib.mu.Unlock()
	if keptCount < 2 {
		t.Fatalf("expected MaintainKeeping reevaluation calls, got %d", keptCount)
	}
}

func TestHelperProcessExit(t *testing.T) {
	if os.Getenv("KYBG_TEST_EXIT_HELPER") != "7" {
		return
	}
	os.Exit(7)
}

func TestSanitizedErrorsAndBoundedSeenKeys(t *testing.T) {
	if got := sanitizedWorkerDetail(classifyStartError(os.ErrNotExist), "fallback"); !strings.Contains(got, "missing") {
		t.Fatalf("unexpected start error detail: %q", got)
	}
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command(exe, "-test.run=^TestHelperProcessExit$")
	cmd.Env = append(os.Environ(), "KYBG_TEST_EXIT_HELPER=7")
	err = cmd.Run()
	if got := sanitizedWorkerDetail(classifyProcessWaitError(err), "fallback"); !strings.Contains(got, "code 7") {
		t.Fatalf("unexpected exit error detail: %q", got)
	}
	seen := newSeenTracker()
	for i := range maxSeenKeys + 50 {
		seen.add("k-" + string(rune('a'+i%26)) + "-" + time.Duration(i).String())
	}
	if len(seen.set) != maxSeenKeys {
		t.Fatalf("expected bounded seen set %d, got %d", maxSeenKeys, len(seen.set))
	}
}

func TestControllerPreservesMatchDuringBackoff(t *testing.T) {
	h := newHarness(t)
	h.setTargetState(gamewindow.Target{HWND: 1, PID: 100}, true, false)
	h.queueWorker("match-after-backoff", nil)
	now := time.Unix(1000, 0)
	deps := h.deps(time.Second)
	deps.now = func() time.Time { return now }
	deps.startWorker = func(string, gamewindow.Target, string) (workerHandle, error) {
		return nil, &workerError{class: "start"}
	}
	cfg := Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}
	ctrl := newController(cfg, normalizeDeps(deps))
	if err := ctrl.init(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = ctrl.lib.Close() })
	t.Cleanup(ctrl.shutdown)
	ctx := context.Background()
	ctrl.step(ctx)
	retryAt := ctrl.retryAt
	if !retryAt.After(now) || ctrl.lastStatus.State != stateError {
		t.Fatal("worker failure did not enter backoff")
	}

	started := matchsignal.Event{Kind: matchsignal.Started, Key: "m-backoff", Mode: "solo", Map: "Vikendi"}
	h.pushEvents(started)
	ctrl.step(ctx)
	if ctrl.active != nil || ctrl.pending == nil || ctrl.pending.key != started.Key {
		t.Fatal("match was not retained while the recorder was backing off")
	}

	now = retryAt
	ctrl.deps.startWorker = h.startFakeWorker
	ctrl.step(ctx)
	if ctrl.active == nil || !ctrl.active.match {
		t.Fatal("the next worker did not attach to the retained match")
	}
	ended := started
	ended.Kind = matchsignal.Ended
	h.pushEvents(ended)
	ctrl.step(ctx)
	if matches := listMP4s(t, filepath.Join(h.root, "matches")); len(matches) != 1 {
		t.Fatalf("expected the retained match to be published, got %d recordings", len(matches))
	}
}

type fakeFileInfo struct {
	os.FileInfo
	size int64
}

func (f fakeFileInfo) Size() int64 { return f.size }
