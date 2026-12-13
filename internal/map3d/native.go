package map3d

import "sync"

// Tile owns a decoded tile. Close releases its native storage.
type Tile struct{ h *handle }

// World owns a native atlas and its resident tiles. Calls are serialized per
// handle, including Close. A bound view retains its own native reference.
type World struct{ h *handle }

// View owns a renderer for a borrowed child window. Create, use and close it
// on the owning UI thread, before destroying the window. A Go UI goroutine
// must use runtime.LockOSThread for that lifetime.
type View struct {
	h     *handle
	owner uint32
}

// Copies of a wrapper share the same lock and closed state.
type handle struct {
	mu  sync.Mutex
	ptr uintptr
}

func (h *handle) use(call func(uintptr) error) error {
	if h == nil {
		return ErrInvalid
	}
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.ptr == 0 {
		return ErrInvalid
	}
	return call(h.ptr)
}

func (h *handle) close(release func(uintptr)) {
	if h == nil {
		return
	}
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.ptr != 0 {
		release(h.ptr)
		h.ptr = 0
	}
}
