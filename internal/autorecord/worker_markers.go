package autorecord

import (
	"errors"
	"strconv"
	"strings"
	"sync"
)

const (
	audioInterruptedMarker = "Game audio was interrupted"
	frameOriginMarker      = "KYBG_FRAME_ORIGIN_NS="
	maxMarkerLineBytes     = 64
)

var errAudioInterrupted = errors.New("game audio was interrupted")

type stderrMarkerWriter struct {
	mu       sync.Mutex
	buf      [maxMarkerLineBytes]byte
	n        int
	overflow bool
	found    bool
	origin   int64
	seenTime bool
}

func (w *stderrMarkerWriter) Write(p []byte) (int, error) {
	w.mu.Lock()
	defer w.mu.Unlock()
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
	if !w.overflow {
		w.readLine(strings.TrimSuffix(string(w.buf[:w.n]), "\r"))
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

func (w *stderrMarkerWriter) readLine(line string) {
	if line == audioInterruptedMarker {
		w.found = true
	}
	value, ok := strings.CutPrefix(line, frameOriginMarker)
	if !ok {
		return
	}
	if !w.seenTime {
		nanos, err := strconv.ParseInt(value, 10, 64)
		if err == nil && nanos > 0 && strconv.FormatInt(nanos, 10) == value {
			w.origin = nanos
		}
	} else {
		w.origin = 0
	}
	w.seenTime = true
}

func (w *stderrMarkerWriter) finish() {
	w.mu.Lock()
	defer w.mu.Unlock()
	w.finishLine()
}

func (w *stderrMarkerWriter) frameOriginUnixNano() int64 {
	w.mu.Lock()
	defer w.mu.Unlock()
	return w.origin
}
