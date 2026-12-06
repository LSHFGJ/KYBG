//go:build windows

package gamewindow

import (
	"sync"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

const (
	gwOwner    uintptr = 4
	gwlStyle   uintptr = ^uintptr(15)
	gwlExStyle uintptr = ^uintptr(19)
)

var (
	user32 = windows.NewLazySystemDLL("user32.dll")

	procEnumWindows              = user32.NewProc("EnumWindows")
	procIsWindowVisible          = user32.NewProc("IsWindowVisible")
	procIsIconic                 = user32.NewProc("IsIconic")
	procGetWindow                = user32.NewProc("GetWindow")
	procGetWindowLongW           = user32.NewProc("GetWindowLongW")
	procGetClassNameW            = user32.NewProc("GetClassNameW")
	procGetWindowTextW           = user32.NewProc("GetWindowTextW")
	procGetWindowThreadProcessId = user32.NewProc("GetWindowThreadProcessId")
	procGetClientRect            = user32.NewProc("GetClientRect")
	procGetWindowPlacement       = user32.NewProc("GetWindowPlacement")

	enumOnce     sync.Once
	enumCallback uintptr
	enumMu       sync.Mutex
	enumHandles  []uintptr
)

type rect struct {
	left   int32
	top    int32
	right  int32
	bottom int32
}

type point struct {
	x int32
	y int32
}

type windowPlacement struct {
	length           uint32
	flags            uint32
	showCmd          uint32
	ptMinPosition    point
	ptMaxPosition    point
	rcNormalPosition rect
}

type windowSize struct {
	width     int32
	height    int32
	minimized bool
}

// Find discovers the active Steam PUBG playable top-level client window.
func Find() (Target, bool, error) {
	state, found, err := FindState()
	return state.Target, found, err
}

// FindState discovers the active Steam PUBG window and reports whether it is minimized.
func FindState() (State, bool, error) {
	return findStateWith(enumTopLevelWindows, inspectWindow)
}

func initEnumCallback() {
	enumCallback = syscall.NewCallback(enumWindowProc)
}

func enumWindowProc(hwnd, _ uintptr) uintptr {
	if isWindowVisible(hwnd) {
		enumHandles = append(enumHandles, hwnd)
	}
	return 1
}

func enumTopLevelWindows() ([]uintptr, error) {
	enumOnce.Do(initEnumCallback)
	enumMu.Lock()
	defer enumMu.Unlock()
	enumHandles = enumHandles[:0]
	r1, _, err := procEnumWindows.Call(enumCallback, 0)
	if r1 == 0 {
		return nil, err
	}
	handles := make([]uintptr, len(enumHandles))
	copy(handles, enumHandles)
	return handles, nil
}

func inspectWindow(hwnd uintptr) (windowInfo, bool) {
	if !isWindowVisible(hwnd) || getOwner(hwnd) != 0 {
		return windowInfo{}, false
	}
	className, ok := windowClassName(hwnd)
	if !ok || className != unrealWindowClass {
		return windowInfo{}, false
	}
	style, exStyle := windowStyles(hwnd)
	size, ok := windowDimensions(hwnd)
	if !ok {
		return windowInfo{}, false
	}
	pid := windowPID(hwnd)
	if pid == 0 {
		return windowInfo{}, false
	}
	exePath, ok := processImagePath(pid)
	if !ok {
		return windowInfo{}, false
	}
	return windowInfo{
		hwnd: hwnd, pid: pid, exePath: exePath, className: className,
		title: windowText(hwnd), style: style, exStyle: exStyle,
		width: size.width, height: size.height, visible: true,
		owned: false, minimized: size.minimized,
	}, true
}

func isWindowVisible(hwnd uintptr) bool {
	r1, _, _ := procIsWindowVisible.Call(hwnd)
	return r1 != 0
}

func isIconic(hwnd uintptr) bool {
	r1, _, _ := procIsIconic.Call(hwnd)
	return r1 != 0
}

func getOwner(hwnd uintptr) uintptr {
	r1, _, _ := procGetWindow.Call(hwnd, gwOwner)
	return r1
}

func windowStyles(hwnd uintptr) (uint32, uint32) {
	style, _, _ := procGetWindowLongW.Call(hwnd, gwlStyle)
	exStyle, _, _ := procGetWindowLongW.Call(hwnd, gwlExStyle)
	return uint32(style), uint32(exStyle)
}

func windowClassName(hwnd uintptr) (string, bool) {
	var buf [256]uint16
	r1, _, _ := procGetClassNameW.Call(hwnd, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
	if r1 == 0 {
		return "", false
	}
	return syscall.UTF16ToString(buf[:r1]), true
}

func windowText(hwnd uintptr) string {
	var buf [256]uint16
	r1, _, _ := procGetWindowTextW.Call(hwnd, uintptr(unsafe.Pointer(&buf[0])), uintptr(len(buf)))
	if r1 == 0 {
		return ""
	}
	return syscall.UTF16ToString(buf[:r1])
}

func windowDimensions(hwnd uintptr) (windowSize, bool) {
	if isIconic(hwnd) {
		var wp windowPlacement
		wp.length = uint32(unsafe.Sizeof(wp))
		r1, _, _ := procGetWindowPlacement.Call(hwnd, uintptr(unsafe.Pointer(&wp)))
		if r1 == 0 {
			return windowSize{}, false
		}
		rc := wp.rcNormalPosition
		return windowSize{width: rc.right - rc.left, height: rc.bottom - rc.top, minimized: true}, true
	}
	var rc rect
	r1, _, _ := procGetClientRect.Call(hwnd, uintptr(unsafe.Pointer(&rc)))
	if r1 == 0 {
		return windowSize{}, false
	}
	return windowSize{width: rc.right - rc.left, height: rc.bottom - rc.top}, true
}

func windowPID(hwnd uintptr) uint32 {
	var pid uint32
	_, _, _ = procGetWindowThreadProcessId.Call(hwnd, uintptr(unsafe.Pointer(&pid)))
	return pid
}

func processImagePath(pid uint32) (string, bool) {
	handle, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return "", false
	}
	defer func() { _ = windows.CloseHandle(handle) }()
	buf := make([]uint16, 32768)
	size := uint32(len(buf))
	if err := windows.QueryFullProcessImageName(handle, 0, &buf[0], &size); err != nil || size == 0 || int(size) > len(buf) {
		return "", false
	}
	return syscall.UTF16ToString(buf[:size]), true
}
