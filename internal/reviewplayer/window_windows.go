package reviewplayer

import (
	"errors"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

func (s *session) openWindow() error {
	name, _ := windows.UTF16PtrFromString("KYBGReviewPlayerWindow")
	title, _ := windows.UTF16PtrFromString("KYBG Review")
	var instance windows.Handle
	err := windows.GetModuleHandleEx(windows.GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, nil, &instance)
	if err != nil {
		return errors.New("player window initialization failed")
	}
	class := windowClass{proc: windowProc, instance: uintptr(instance), name: name}
	atom, _, callErr := registerClass.Call(uintptr(unsafe.Pointer(&class)))
	if atom == 0 && callErr != syscall.Errno(1410) {
		return errors.New("player window registration failed")
	}
	hwnd, _, _ := createWindow.Call(0, uintptr(unsafe.Pointer(name)), uintptr(unsafe.Pointer(title)), 0x10cf0000, 0x80000000, 0x80000000, 960, 600, 0, 0, uintptr(instance), 0)
	if hwnd == 0 {
		return errors.New("player window creation failed")
	}
	s.hwnd = hwnd
	return nil
}

func windowProcedure(hwnd, msg, wparam, lparam uintptr) uintptr {
	switch msg {
	case 2:
		if active != nil && !active.closing {
			_, _, _ = postQuitMessage.Call(0)
		}
		return 0
	case 5:
		if active != nil && active.player != nil {
			method(active.player, 32)
		}
	case 15:
		var ps paintStruct
		_, _, _ = beginPaint.Call(hwnd, uintptr(unsafe.Pointer(&ps)))
		if active != nil && active.player != nil {
			method(active.player, 32)
		}
		_, _, _ = endPaint.Call(hwnd, uintptr(unsafe.Pointer(&ps)))
		return 0
	}
	result, _, _ := defWindowProc.Call(hwnd, msg, wparam, lparam)
	return result
}
