//go:build windows && amd64

package map3d

import (
	"runtime"
	"slices"
	"unsafe"

	"golang.org/x/sys/windows"
)

func worldConfig(a *Atlas, budget uintptr) (Config, error) {
	if a == nil || !validRoot(a.Root) || !slices.Contains(variants, a.Variant) {
		return Config{}, ErrInvalid
	}
	m, ok := LookupMap(a.Map.Slug)
	if !ok || m.Slug != a.Map.Slug {
		return Config{}, ErrInvalid
	}
	c := Config{Budget: budget}
	var err error
	if c.Root, err = windows.BytePtrFromString(a.Root); err != nil {
		return Config{}, ErrInvalid
	}
	if c.Map, err = windows.BytePtrFromString(m.Slug); err != nil {
		return Config{}, ErrInvalid
	}
	if c.Variant, err = windows.BytePtrFromString(a.Variant); err != nil {
		return Config{}, ErrInvalid
	}
	return c, nil
}

// OpenWorld opens a discovered atlas with a CPU residency budget in bytes.
func OpenWorld(atlas *Atlas, budget uintptr) (*World, error) {
	c, err := worldConfig(atlas, budget)
	if err != nil {
		return nil, err
	}
	err = resolve(worldOpen, worldLoad, worldEvict, worldNeighborhood, worldStats, worldQuery, worldClear, worldClose)
	if err != nil {
		return nil, err
	}
	var ptr uintptr
	code, _, _ := worldOpen.Call(uintptr(unsafe.Pointer(&c)), uintptr(unsafe.Pointer(&ptr)))
	runtime.KeepAlive(c)
	h, err := openResult(code, ptr)
	if err != nil {
		return nil, err
	}
	return &World{h: h}, nil
}

func (w *World) LoadTile(x, z int32) error {
	return w.h.use(func(ptr uintptr) error {
		code, _, _ := worldLoad.Call(ptr, uintptr(x), uintptr(z))
		return Status(code).err()
	})
}

func (w *World) Evict(x, z int32) error {
	return w.h.use(func(ptr uintptr) error {
		code, _, _ := worldEvict.Call(ptr, uintptr(x), uintptr(z))
		return Status(code).err()
	})
}

func (w *World) Neighborhood(focus *Focus) (Window, error) {
	var window Window
	if focus == nil {
		return window, ErrInvalid
	}
	err := w.h.use(func(ptr uintptr) error {
		code, _, _ := worldNeighborhood.Call(ptr, uintptr(unsafe.Pointer(focus)), uintptr(unsafe.Pointer(&window)))
		return Status(code).err()
	})
	return window, err
}

func (w *World) Stats() (Stats, error) {
	var stats Stats
	err := w.h.use(func(ptr uintptr) error {
		code, _, _ := worldStats.Call(ptr, uintptr(unsafe.Pointer(&stats)))
		return Status(code).err()
	})
	return stats, err
}

// QueryRayWorld borrows an exclusive slice of 1..65536 world-space jobs.
// Per-job results are valid only if the batch succeeds.
func (w *World) QueryRayWorld(jobs []WorldJob) error {
	if len(jobs) == 0 || len(jobs) > maxJobs {
		return ErrInvalid
	}
	return w.h.use(func(ptr uintptr) error {
		code, _, _ := worldQuery.Call(ptr, uintptr(unsafe.Pointer(&jobs[0])), uintptr(len(jobs)))
		return Status(code).err()
	})
}

func (w *World) Clear() error {
	return w.h.use(func(ptr uintptr) error {
		code, _, _ := worldClear.Call(ptr)
		return Status(code).err()
	})
}

func (w *World) Close() error {
	w.h.close(func(ptr uintptr) { _, _, _ = worldClose.Call(ptr) })
	return nil
}
