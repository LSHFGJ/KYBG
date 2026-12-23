//go:build windows && amd64

package map3d

import (
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

const maxViewDimension = 16384

// CreateView fills in the v1 descriptor header for an offscreen shared view.
func CreateView(desc ViewDesc) (*View, error) {
	if desc.WidthPx > maxViewDimension || desc.HeightPx > maxViewDimension {
		return nil, ErrInvalid
	}
	err := resolve(viewCreate, viewBind, viewResize, viewCamera, viewAppend, viewSeek, viewPresent, viewShared, viewDestroy, viewSetOverlay)
	if err != nil {
		return nil, err
	}
	desc.Bytes = uint32(unsafe.Sizeof(desc))
	desc.ABI = 1
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	var ptr uintptr
	code, _, _ := viewCreate.Call(uintptr(unsafe.Pointer(&desc)), uintptr(unsafe.Pointer(&ptr)))
	h, err := openResult(code, ptr)
	if err != nil {
		return nil, err
	}
	return &View{h: h, owner: windows.GetCurrentThreadId()}, nil
}

func (v *View) use(call func(uintptr) error) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if v.owner != windows.GetCurrentThreadId() {
		return ErrInvalid
	}
	return v.h.use(call)
}

func (v *View) BindWorld(w *World) error {
	if w == nil {
		return ErrInvalid
	}
	return v.use(func(view uintptr) error {
		return w.h.use(func(world uintptr) error {
			code, _, _ := viewBind.Call(view, world)
			return Status(code).err()
		})
	})
}

func (v *View) Resize(width, height uint32) error {
	return v.use(func(ptr uintptr) error {
		code, _, _ := viewResize.Call(ptr, uintptr(width), uintptr(height))
		return Status(code).err()
	})
}

func (v *View) SetCamera(camera Camera) error {
	camera.Bytes = uint32(unsafe.Sizeof(camera))
	return v.use(func(ptr uintptr) error {
		code, _, _ := viewCamera.Call(ptr, uintptr(unsafe.Pointer(&camera)))
		return Status(code).err()
	})
}

// Append requires strictly increasing MatchUs for each anonymous player.
func (v *View) Append(points []TrackPoint) error {
	if len(points) == 0 {
		return ErrInvalid
	}
	return v.use(func(ptr uintptr) error {
		code, _, _ := viewAppend.Call(ptr, uintptr(unsafe.Pointer(&points[0])), uintptr(len(points)))
		return Status(code).err()
	})
}

func (v *View) SeekMatchUs(matchUs int64) error {
	return v.use(func(ptr uintptr) error {
		code, _, _ := viewSeek.Call(ptr, uintptr(matchUs))
		return Status(code).err()
	})
}

// PresentIfDirty preserves Pending and Idle as successful statuses.
func (v *View) PresentIfDirty() (FrameStatus, Status, error) {
	var frame FrameStatus
	status := ErrInvalid
	err := v.use(func(ptr uintptr) error {
		code, _, _ := viewPresent.Call(ptr, uintptr(unsafe.Pointer(&frame)))
		status = Status(code)
		return status.err()
	})
	return frame, status, err
}

func (v *View) SharedInfo() (Shared, error) {
	var info Shared
	err := v.use(func(ptr uintptr) error {
		code, _, _ := viewShared.Call(ptr, uintptr(unsafe.Pointer(&info)))
		return Status(code).err()
	})
	return info, err
}

func (v *View) Close() error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if v.owner != windows.GetCurrentThreadId() {
		return ErrInvalid
	}
	v.h.close(func(ptr uintptr) { _, _, _ = viewDestroy.Call(ptr) })
	return nil
}

func (v *View) SetOverlay(overlay Overlay) error {
	overlay.Bytes = uint32(unsafe.Sizeof(overlay))
	return v.use(func(ptr uintptr) error {
		code, _, _ := viewSetOverlay.Call(ptr, uintptr(unsafe.Pointer(&overlay)))
		return Status(code).err()
	})
}

// ClearTracks drops appended replay tracks while keeping the view and bound
// world alive. Older DLLs lacking this symbol return ErrUnsupported.
func (v *View) ClearTracks() error {
	if err := resolve(viewClearTracks); err != nil {
		return err
	}
	return v.use(func(ptr uintptr) error {
		code, _, _ := viewClearTracks.Call(ptr)
		return Status(code).err()
	})
}
