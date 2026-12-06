package autorecord

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"sync"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

const (
	audioInterruptedMarker = "Game audio was interrupted"
	maxMarkerLineBytes     = 64
)

var errAudioInterrupted = errors.New("game audio was interrupted")

type stderrMarkerWriter struct {
	mu       sync.Mutex
	buf      [maxMarkerLineBytes]byte
	n        int
	overflow bool
	found    bool
}

func (w *stderrMarkerWriter) Write(p []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.found {
		return len(p), nil
	}
	for _, b := range p {
		if b == '\n' {
			w.finishLine()
			continue
		}
		if w.overflow {
			continue
		}
		if w.n >= len(w.buf) {
			w.overflow = true
			continue
		}
		w.buf[w.n] = b
		w.n++
	}
	return len(p), nil
}

func (w *stderrMarkerWriter) finishLine() {
	line := strings.TrimRight(string(w.buf[:w.n]), "\r")
	if !w.overflow && line == audioInterruptedMarker {
		w.found = true
	}
	w.n = 0
	w.overflow = false
}

func (w *stderrMarkerWriter) matched() bool {
	w.mu.Lock()
	defer w.mu.Unlock()
	if w.found {
		return true
	}
	return !w.overflow && strings.TrimRight(string(w.buf[:w.n]), "\r") == audioInterruptedMarker
}

type seenTracker struct {
	set   map[string]bool
	order []string
}

func newSeenTracker() seenTracker {
	return seenTracker{set: make(map[string]bool, maxSeenKeys)}
}

func (s *seenTracker) has(key string) bool {
	return key != "" && s.set[key]
}

func (s *seenTracker) add(key string) {
	if key == "" || s.set[key] {
		return
	}
	if len(s.order) >= maxSeenKeys {
		oldest := s.order[0]
		s.order = s.order[1:]
		delete(s.set, oldest)
	}
	s.set[key] = true
	s.order = append(s.order, key)
}

type workerError struct {
	class   string
	code    int
	hasCode bool
}

func (e *workerError) Error() string {
	switch e.class {
	case "missing":
		return "Recorder failed to start (executable missing)"
	case "permission":
		return "Recorder failed to start (permission denied)"
	case "start", "pipe":
		return "Recorder failed to start"
	case "stop":
		return "Recorder stop failed"
	case "timeout":
		return "Recorder timed out during stop"
	case "crash":
		return fmt.Sprintf("Recorder crashed (code 0x%08X)", uint32(e.code))
	case "exit":
		if e.hasCode {
			return fmt.Sprintf("Recorder exited (code %d)", e.code)
		}
		return "Recorder exited with an error"
	default:
		return "Recorder process failed"
	}
}

func workerExitOutcome(err error) (clean bool, audioWarn bool) {
	if err == nil {
		return true, false
	}
	if errors.Is(err, errAudioInterrupted) {
		return true, true
	}
	return false, false
}

func classifyStartError(err error) error {
	if errors.Is(err, os.ErrNotExist) {
		return &workerError{class: "missing"}
	}
	if errors.Is(err, os.ErrPermission) {
		return &workerError{class: "permission"}
	}
	return &workerError{class: "start"}
}

func classifyProcessWaitError(err error) error {
	var exitErr *exec.ExitError
	if !errors.As(err, &exitErr) {
		return &workerError{class: "wait"}
	}
	code := exitErr.ExitCode()
	if uint32(code) >= 0xC0000000 {
		return &workerError{class: "crash", code: code, hasCode: true}
	}
	return &workerError{class: "exit", code: code, hasCode: true}
}

func sanitizedWorkerDetail(err error, fallback string) string {
	var we *workerError
	if errors.As(err, &we) {
		return we.Error()
	}
	var exitErr *exec.ExitError
	if errors.As(err, &exitErr) {
		return classifyProcessWaitError(exitErr).Error()
	}
	return fallback
}

func (c *controller) maintainCurrent() error {
	if c.keptPath == "" {
		return c.lib.Maintain()
	}
	err := c.lib.MaintainKeeping(c.keptPath)
	if isMissingKeptPathErr(err) {
		c.keptPath = ""
		return c.lib.Maintain()
	}
	return err
}

func isMissingKeptPathErr(err error) bool {
	return errors.Is(err, recordinglibrary.ErrNotOwned) ||
		errors.Is(err, recordinglibrary.ErrUnsafePath) ||
		errors.Is(err, os.ErrNotExist) ||
		os.IsNotExist(err)
}

func (c *controller) handleSpaceOrError(err error, fallback string) {
	if errors.Is(err, recordinglibrary.ErrNoSpace) {
		c.noSpace = true
		c.emit(stateError, "Recording quota or disk space full")
		return
	}
	c.noteFailure(fallback)
}

func (c *controller) noteFailure(detail string) {
	if c.failBackoff == 0 {
		c.failBackoff = initialFailureBackoff
	} else {
		c.failBackoff = min(c.failBackoff*2, maxFailureBackoff)
	}
	c.retryAt = c.deps.now().Add(c.failBackoff)
	c.emit(stateError, detail)
}

func (c *controller) emit(state, detail string) {
	next := Status{State: state, Detail: detail, Latest: c.latest}
	if c.hasStatus && next == c.lastStatus {
		return
	}
	c.lastStatus = next
	c.hasStatus = true
	if c.deps.notify != nil {
		c.deps.notify(next)
	}
}

func savedDetail(seg *segment, audioWarn bool) string {
	base := "Saved session"
	if seg.match {
		base = formatDetail("Saved match", seg.mode, seg.mapName)
	}
	if audioWarn {
		return base + "; game audio was interrupted"
	}
	return base
}

func formatDetail(prefix, mode, mapName string) string {
	var parts []string
	if m := strings.TrimSpace(mapName); m != "" {
		parts = append(parts, m)
	}
	if m := strings.TrimSpace(mode); m != "" {
		parts = append(parts, m)
	}
	if len(parts) == 0 {
		return prefix
	}
	return fmt.Sprintf("%s (%s)", prefix, strings.Join(parts, ", "))
}

func firstNonEmpty(primary, fallback string) string {
	if strings.TrimSpace(primary) != "" {
		return primary
	}
	return fallback
}
