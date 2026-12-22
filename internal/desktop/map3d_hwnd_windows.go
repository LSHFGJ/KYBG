//go:build windows

package desktop

import (
	"math"
	"runtime"
	"sync"
	"syscall"
	"unsafe"

	"github.com/egoist/mygo/ui"
	"golang.org/x/sys/windows"
)

const (
	map3dHWNDClassName = "KYBGMap3DViewport"
	map3dDefaultDPI    = 96

	winWSChild        = 0x40000000
	winWSClipSiblings = 0x04000000

	winSWHide = 0

	winSWPNoSize     = 0x0001
	winSWPNoMove     = 0x0002
	winSWPNoActivate = 0x0010
	winSWPShowWindow = 0x0040

	winIDCArrow = 32512

	winWMPaint          = 0x000F
	winWMEraseBkgnd     = 0x0014
	winWMMouseMove      = 0x0200
	winWMLButtonDown    = 0x0201
	winWMLButtonUp      = 0x0202
	winWMRButtonDown    = 0x0204
	winWMRButtonUp      = 0x0205
	winWMMButtonDown    = 0x0207
	winWMMButtonUp      = 0x0208
	winWMMouseWheel     = 0x020A
	winWMCaptureChanged = 0x0215
)

const (
	map3dDragNone uint8 = iota
	map3dDragOrbit
	map3dDragPan
)

var (
	map3dUser32   = windows.NewLazySystemDLL("user32.dll")
	map3dKernel32 = windows.NewLazySystemDLL("kernel32.dll")

	procMap3DRegisterClassExW = map3dUser32.NewProc("RegisterClassExW")
	procMap3DCreateWindowExW  = map3dUser32.NewProc("CreateWindowExW")
	procMap3DDestroyWindow    = map3dUser32.NewProc("DestroyWindow")
	procMap3DDefWindowProcW   = map3dUser32.NewProc("DefWindowProcW")
	procMap3DShowWindow       = map3dUser32.NewProc("ShowWindow")
	procMap3DSetWindowPos     = map3dUser32.NewProc("SetWindowPos")
	procMap3DGetDpiForWindow  = map3dUser32.NewProc("GetDpiForWindow")
	procMap3DSetCapture       = map3dUser32.NewProc("SetCapture")
	procMap3DReleaseCapture   = map3dUser32.NewProc("ReleaseCapture")
	procMap3DLoadCursorW      = map3dUser32.NewProc("LoadCursorW")
	procMap3DBeginPaint       = map3dUser32.NewProc("BeginPaint")
	procMap3DEndPaint         = map3dUser32.NewProc("EndPaint")
	procMap3DGetModuleHandleW = map3dKernel32.NewProc("GetModuleHandleW")

	map3dClassOnce sync.Once
	map3dClassErr  error
	map3dHostMap   sync.Map
)

type wndClassExW struct {
	cbSize        uint32
	style         uint32
	lpfnWndProc   uintptr
	cbClsExtra    int32
	cbWndExtra    int32
	hInstance     uintptr
	hIcon         uintptr
	hCursor       uintptr
	hbrBackground uintptr
	lpszMenuName  *uint16
	lpszClassName *uint16
	hIconSm       uintptr
}

type map3dPixelRect struct {
	x, y, w, h int32
}

type map3dHWNDHost struct {
	hwnd          uintptr
	failed        bool
	visible       bool
	bounds        map3dPixelRect
	hasRect       bool
	drag          uint8
	lastX         int
	lastY         int
	rightDownX    int
	rightDownY    int
	rightDragged  bool
	camera        *map3dCameraState
	onInput       func()
	onContextMenu func(px, py int)
}

func registerMap3DWindowClass() error {
	map3dClassOnce.Do(func() {
		className, err := windows.UTF16PtrFromString(map3dHWNDClassName)
		if err != nil {
			map3dClassErr = err
			return
		}
		hInst, _, _ := procMap3DGetModuleHandleW.Call(0)
		cursor, _, _ := procMap3DLoadCursorW.Call(0, winIDCArrow)
		wc := wndClassExW{
			cbSize:        uint32(unsafe.Sizeof(wndClassExW{})),
			lpfnWndProc:   syscall.NewCallback(map3dWndProc),
			hInstance:     hInst,
			hCursor:       cursor,
			lpszClassName: className,
		}
		atom, _, regErr := procMap3DRegisterClassExW.Call(uintptr(unsafe.Pointer(&wc)))
		if atom == 0 {
			map3dClassErr = regErr
		}
	})
	return map3dClassErr
}

func (h *map3dHWNDHost) ensure(parentHWND uintptr, rect map3dPixelRect) bool {
	if h.hwnd != 0 {
		return true
	}
	if h.failed || parentHWND == 0 || rect.w <= 0 || rect.h <= 0 {
		return false
	}
	if err := registerMap3DWindowClass(); err != nil {
		h.failed = true
		return false
	}
	className, err := windows.UTF16PtrFromString(map3dHWNDClassName)
	if err != nil {
		h.failed = true
		return false
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	hInst, _, _ := procMap3DGetModuleHandleW.Call(0)
	hwnd, _, _ := procMap3DCreateWindowExW.Call(
		0,
		uintptr(unsafe.Pointer(className)),
		0,
		winWSChild|winWSClipSiblings,
		uintptr(rect.x), uintptr(rect.y), uintptr(rect.w), uintptr(rect.h),
		parentHWND, 0, hInst, 0,
	)
	if hwnd == 0 {
		h.failed = true
		return false
	}
	h.hwnd = hwnd
	h.bounds = rect
	h.hasRect = true
	h.visible = false
	map3dHostMap.Store(hwnd, h)
	return true
}

func (h *map3dHWNDHost) setBounds(rect map3dPixelRect) bool {
	if h.hwnd == 0 || (h.hasRect && h.bounds == rect) {
		return false
	}
	sizeChanged := !h.hasRect || h.bounds.w != rect.w || h.bounds.h != rect.h
	h.bounds = rect
	h.hasRect = true
	_, _, _ = procMap3DSetWindowPos.Call(
		h.hwnd, 0,
		uintptr(rect.x), uintptr(rect.y), uintptr(rect.w), uintptr(rect.h),
		winSWPNoActivate,
	)
	return sizeChanged
}

func (h *map3dHWNDHost) show() {
	if h.hwnd == 0 || h.visible {
		return
	}
	_, _, _ = procMap3DSetWindowPos.Call(
		h.hwnd, 0, 0, 0, 0, 0,
		winSWPNoMove|winSWPNoSize|winSWPNoActivate|winSWPShowWindow,
	)
	h.visible = true
}

func (h *map3dHWNDHost) hide() {
	if h.hwnd == 0 || !h.visible {
		return
	}
	if h.drag != map3dDragNone {
		h.drag = map3dDragNone
		_, _, _ = procMap3DReleaseCapture.Call()
	}
	_, _, _ = procMap3DShowWindow.Call(h.hwnd, winSWHide)
	h.visible = false
}

func (h *map3dHWNDHost) destroy() {
	if h.hwnd == 0 {
		return
	}
	hwnd := h.hwnd
	h.hwnd = 0
	h.visible = false
	h.hasRect = false
	h.drag = map3dDragNone
	map3dHostMap.Delete(hwnd)
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	_, _, _ = procMap3DDestroyWindow.Call(hwnd)
}

func map3dWindowScale(parentHWND uintptr) float64 {
	dpi := uint32(map3dDefaultDPI)
	if parentHWND != 0 && procMap3DGetDpiForWindow.Find() == nil {
		if d, _, _ := procMap3DGetDpiForWindow.Call(parentHWND); d != 0 {
			dpi = uint32(d)
		}
	}
	return float64(dpi) / float64(map3dDefaultDPI)
}

func map3dPixelBounds(parentHWND uintptr, bounds ui.Rect) map3dPixelRect {
	scale := map3dWindowScale(parentHWND)
	return map3dPixelRect{
		x: int32(math.Round(float64(bounds.X) * scale)),
		y: int32(math.Round(float64(bounds.Y) * scale)),
		w: max(int32(0), int32(math.Round(float64(bounds.W)*scale))),
		h: max(int32(0), int32(math.Round(float64(bounds.H)*scale))),
	}
}
