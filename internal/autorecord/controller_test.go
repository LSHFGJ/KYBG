package autorecord

import (
	"context"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

type fakeWorker struct {
	output    string
	payload   []byte
	exitErr   error
	wedged    bool
	killed    atomic.Bool
	done      chan error
	stopOnce  sync.Once
	closeOnce sync.Once
}

func newFakeWorker(output string, payload []byte, exitErr error, wedged bool) *fakeWorker {
	return &fakeWorker{output: output, payload: payload, exitErr: exitErr, wedged: wedged, done: make(chan error, 1)}
}

func (w *fakeWorker) Done() <-chan error { return w.done }

func (w *fakeWorker) Stop() error {
	if w.wedged {
		return nil
	}
	w.finish(w.exitErr)
	return nil
}

func (w *fakeWorker) Kill() error {
	w.killed.Store(true)
	w.finish(&workerError{class: "exit", code: 1, hasCode: true})
	return nil
}

func (w *fakeWorker) finish(err error) {
	w.stopOnce.Do(func() {
		if len(w.payload) > 0 {
			_ = os.WriteFile(w.output, w.payload, 0o600)
		}
		w.closeOnce.Do(func() {
			w.done <- err
			close(w.done)
		})
	})
}

type queuedWorkerSpec struct {
	payload []byte
	exitErr error
	wedged  bool
}

type fakeHarness struct {
	mu        sync.Mutex
	root      string
	target    gamewindow.Target
	found     bool
	minimized bool
	findErr   error
	pollQueue [][]matchsignal.Event
	pollErr   error
	workers   []*fakeWorker
	nextSpecs []queuedWorkerSpec
	statuses  []Status
	statusCh  chan Status
}

func newHarness(t *testing.T) *fakeHarness {
	t.Helper()
	return &fakeHarness{root: t.TempDir(), target: gamewindow.Target{HWND: 1001, PID: 4242}, statusCh: make(chan Status, 64)}
}

func (h *fakeHarness) setTarget(found bool) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.found = found
}

func (h *fakeHarness) setTargetState(target gamewindow.Target, found, minimized bool) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.target, h.found, h.minimized = target, found, minimized
}

func (h *fakeHarness) pushEvents(events ...matchsignal.Event) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.pollQueue = append(h.pollQueue, events)
}

func (h *fakeHarness) setPollError(err error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.pollErr = err
}

func (h *fakeHarness) queueWorker(payload string, exitErr error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.nextSpecs = append(h.nextSpecs, queuedWorkerSpec{payload: []byte(payload), exitErr: exitErr})
}

func (h *fakeHarness) queueWedgedWorker(payload string) {
	h.mu.Lock()
	defer h.mu.Unlock()
	h.nextSpecs = append(h.nextSpecs, queuedWorkerSpec{payload: []byte(payload), wedged: true})
}

func (h *fakeHarness) workerAt(idx int) *fakeWorker {
	h.mu.Lock()
	defer h.mu.Unlock()
	if idx >= len(h.workers) {
		return nil
	}
	return h.workers[idx]
}

func (h *fakeHarness) workerCount() int {
	h.mu.Lock()
	defer h.mu.Unlock()
	return len(h.workers)
}

func (h *fakeHarness) Poll() ([]matchsignal.Event, error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.pollErr != nil {
		return nil, h.pollErr
	}
	if len(h.pollQueue) == 0 {
		return nil, nil
	}
	ev := h.pollQueue[0]
	h.pollQueue = h.pollQueue[1:]
	return ev, nil
}

func (h *fakeHarness) startFakeWorker(_ string, _ gamewindow.Target, out string) (workerHandle, error) {
	h.mu.Lock()
	defer h.mu.Unlock()
	var spec queuedWorkerSpec
	if len(h.nextSpecs) > 0 {
		spec = h.nextSpecs[0]
		h.nextSpecs = h.nextSpecs[1:]
	}
	w := newFakeWorker(out, spec.payload, spec.exitErr, spec.wedged)
	h.workers = append(h.workers, w)
	return w, nil
}

func (h *fakeHarness) deps(maintainEvery time.Duration) controllerDeps {
	return controllerDeps{
		notify: func(st Status) {
			h.mu.Lock()
			h.statuses = append(h.statuses, st)
			h.mu.Unlock()
			select {
			case h.statusCh <- st:
			default:
			}
		},
		findState: func() (gamewindow.State, bool, error) {
			h.mu.Lock()
			defer h.mu.Unlock()
			return gamewindow.State{Target: h.target, Minimized: h.minimized}, h.found, h.findErr
		},
		openLibrary: func(opts recordinglibrary.Options) (libraryHandle, error) {
			return recordinglibrary.Open(opts)
		},
		newSignals:    func(string) signalPoller { return h },
		startWorker:   h.startFakeWorker,
		pollInterval:  10 * time.Millisecond,
		maintainEvery: maintainEvery,
		stopTimeout:   100 * time.Millisecond,
		killGrace:     50 * time.Millisecond,
		windowMisses:  3,
	}
}

func (h *fakeHarness) waitForWorkers(t *testing.T, count int) {
	t.Helper()
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		if h.workerCount() >= count {
			return
		}
		time.Sleep(5 * time.Millisecond)
	}
	t.Fatalf("timed out waiting for %d workers (got %d)", count, h.workerCount())
}

func (h *fakeHarness) waitForSaved(t *testing.T, wantCount int) []Status {
	t.Helper()
	var saved []Status
	deadline := time.After(2 * time.Second)
	for len(saved) < wantCount {
		select {
		case st := <-h.statusCh:
			if st.State == stateSaved {
				saved = append(saved, st)
			}
		case <-deadline:
			t.Fatalf("timed out waiting for %d saved statuses (got %d)", wantCount, len(saved))
		}
	}
	return saved
}

func listMP4s(t *testing.T, dir string) []string {
	t.Helper()
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	var out []string
	for _, entry := range entries {
		if !entry.IsDir() && filepath.Ext(entry.Name()) == ".mp4" {
			out = append(out, filepath.Join(dir, entry.Name()))
		}
	}
	return out
}

func TestControllerConsecutiveGames(t *testing.T) {
	h := newHarness(t)
	h.setTarget(true)
	h.queueWorker("match1", nil)
	h.queueWorker("match2", nil)
	h.queueWorker("", nil)
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()
	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m1", Mode: "squad-fpp", Map: "Erangel"})
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m1", Mode: "squad-fpp", Map: "Erangel"})
	h.waitForSaved(t, 1)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: "m2", Mode: "solo", Map: "Miramar"})
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: "m2", Mode: "solo", Map: "Miramar"})
	saved := h.waitForSaved(t, 1)
	h.waitForWorkers(t, 3)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}
	if len(listMP4s(t, filepath.Join(h.root, "matches"))) != 2 || len(listMP4s(t, filepath.Join(h.root, "sessions"))) != 0 {
		t.Fatalf("unexpected match/session file counts")
	}
	if saved[0].Latest == "" {
		t.Fatalf("expected non-empty Latest on saved status")
	}
}
