//go:build windows && amd64

package map3d

import (
	"fmt"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	dll       = windows.NewLazyDLL("kybg_map3d.dll")
	tileOpen  = dll.NewProc("kybg_map3d_v1_open")
	tileCast  = dll.NewProc("kybg_map3d_v1_cast")
	tileName  = dll.NewProc("kybg_map3d_v1_name")
	tileClose = dll.NewProc("kybg_map3d_v1_close")

	worldOpen         = dll.NewProc("kybg_map3d_v1_world_open")
	worldLoad         = dll.NewProc("kybg_map3d_v1_load_tile")
	worldEvict        = dll.NewProc("kybg_map3d_v1_evict")
	worldNeighborhood = dll.NewProc("kybg_map3d_v1_neighborhood")
	worldStats        = dll.NewProc("kybg_map3d_v1_world_stats")
	worldQuery        = dll.NewProc("kybg_map3d_v1_query_ray_world")
	worldClear        = dll.NewProc("kybg_map3d_v1_world_clear")
	worldClose        = dll.NewProc("kybg_map3d_v1_world_close")

	viewCreate      = dll.NewProc("kybg_view_v1_create")
	viewBind        = dll.NewProc("kybg_view_v1_bind_world")
	viewResize      = dll.NewProc("kybg_view_v1_resize")
	viewCamera      = dll.NewProc("kybg_view_v1_camera")
	viewAppend      = dll.NewProc("kybg_view_v1_append")
	viewSeek        = dll.NewProc("kybg_view_v1_seek")
	viewPresent     = dll.NewProc("kybg_view_v1_present_if_dirty")
	viewShared      = dll.NewProc("kybg_view_v1_shared")
	viewSetOverlay  = dll.NewProc("kybg_view_v1_set_overlay")
	viewClearTracks = dll.NewProc("kybg_view_v1_clear_tracks")
	viewDestroy     = dll.NewProc("kybg_view_v1_destroy")
)

const maxJobs = 65536

// Resolve a handle's entire API, including its destructor, before acquiring
// ownership. LazyProc.Call panics if a symbol is absent.
func resolve(procs ...*windows.LazyProc) error {
	for _, proc := range procs {
		if err := proc.Find(); err != nil {
			return fmt.Errorf("%w: %s: %w", ErrUnsupported, proc.Name, err)
		}
	}
	return nil
}

// LazyProc.Call keeps inline unsafe.Pointer conversions alive through the
// synchronous syscall. The v1 functions return signed status, never LastError.
func openResult(code, ptr uintptr) (*handle, error) {
	if err := Status(code).err(); err != nil {
		return nil, err
	}
	if ptr == 0 {
		return nil, ErrInvalid
	}
	return &handle{ptr: ptr}, nil
}

func OpenTile(data []byte) (*Tile, error) {
	const headerBytes = 24
	if len(data) < headerBytes || len(data) > maxTileBytes {
		return nil, ErrInvalid
	}
	if err := resolve(tileOpen, tileCast, tileName, tileClose); err != nil {
		return nil, err
	}
	var ptr uintptr
	code, _, _ := tileOpen.Call(uintptr(unsafe.Pointer(&data[0])), uintptr(len(data)), uintptr(unsafe.Pointer(&ptr)))
	h, err := openResult(code, ptr)
	if err != nil {
		return nil, err
	}
	return &Tile{h: h}, nil
}

// Cast borrows an exclusive slice of initialized tile-local jobs. Discard
// all outputs on error.
func (t *Tile) Cast(jobs []Job) error {
	if len(jobs) == 0 || len(jobs) > maxJobs {
		return ErrInvalid
	}
	return t.h.use(func(ptr uintptr) error {
		code, _, _ := tileCast.Call(ptr, uintptr(unsafe.Pointer(&jobs[0])), uintptr(len(jobs)))
		return Status(code).err()
	})
}

func (t *Tile) Name(span uint32) (string, error) {
	var name string
	err := t.h.use(func(ptr uintptr) error {
		var data *byte
		n, _, _ := tileName.Call(ptr, uintptr(span), uintptr(unsafe.Pointer(&data)))
		if data == nil {
			return ErrMissing
		}
		if n > maxTileBytes {
			return ErrFormat
		}
		// Copy the borrowed bytes while Close is excluded.
		name = string(unsafe.Slice(data, n))
		return nil
	})
	return name, err
}

func (t *Tile) Close() error {
	t.h.close(func(ptr uintptr) { _, _, _ = tileClose.Call(ptr) })
	return nil
}
