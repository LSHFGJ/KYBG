package reviewplayer

import (
	"errors"
	"fmt"
	"runtime"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

var (
	user32           = windows.NewLazySystemDLL("user32.dll")
	ole32            = windows.NewLazySystemDLL("ole32.dll")
	mfplay           = windows.NewLazySystemDLL("mfplay.dll")
	registerClass    = user32.NewProc("RegisterClassW")
	createWindow     = user32.NewProc("CreateWindowExW")
	destroyWindow    = user32.NewProc("DestroyWindow")
	defWindowProc    = user32.NewProc("DefWindowProcW")
	getMessage       = user32.NewProc("GetMessageW")
	translateMessage = user32.NewProc("TranslateMessage")
	dispatchMessage  = user32.NewProc("DispatchMessageW")
	postQuitMessage  = user32.NewProc("PostQuitMessage")
	beginPaint       = user32.NewProc("BeginPaint")
	endPaint         = user32.NewProc("EndPaint")
	coInitialize     = ole32.NewProc("CoInitializeEx")
	coUninitialize   = ole32.NewProc("CoUninitialize")
	propVariantClear = ole32.NewProc("PropVariantClear")
	createPlayer     = mfplay.NewProc("MFPCreateMediaPlayer")
	playerMutex      sync.Mutex
	active           *session
)

type windowClass struct {
	style                              uint32
	proc                               uintptr
	clsExtra, wndExtra                 int32
	instance, icon, cursor, background uintptr
	menu, name                         *uint16
}
type message struct {
	hwnd           uintptr
	msg            uint32
	wparam, lparam uintptr
	time           uint32
	x, y           int32
	private        uint32
}
type paintStruct struct {
	dc                 uintptr
	erase              int32
	rect               [4]int32
	restore, incUpdate int32
	reserved           [32]byte
}
type variant struct {
	kind, r1, r2, r3 uint16
	value            [2]uintptr
}
type session struct {
	player   *nativeObject
	hwnd     uintptr
	offset   int64
	err      error
	closing  bool
	callback callback
	onSeek   func(SeekStatus)
}
type callback struct {
	vtable *callbackVtable
	refs   atomic.Uint32
}
type callbackVtable struct{ query, addRef, release, event uintptr }
type nativeObject struct{ vtable *[39]uintptr }
type eventHeader struct {
	kind   uint32
	result int32
	player *nativeObject
	state  uint32
	store  uintptr
}

var cbVtable = callbackVtable{syscall.NewCallback(queryInterface), syscall.NewCallback(addRef), syscall.NewCallback(release), syscall.NewCallback(onEvent)}
var windowProc = syscall.NewCallback(windowProcedure)
var zeroGUID windows.GUID
var iidUnknown = windows.GUID{Data1: 0, Data2: 0, Data3: 0, Data4: [8]byte{0xc0, 0, 0, 0, 0, 0, 0, 0x46}}
var iidCallback = windows.GUID{Data1: 0x766c8ffb, Data2: 0x5fdb, Data3: 0x4fea, Data4: [8]byte{0xa2, 0x8d, 0xb9, 0x12, 0x99, 0x6f, 0x51, 0xbd}}

// Run opens a local MP4 at offset and blocks until the player closes.
// It must run in the dedicated player subprocess, not on the GUI thread.
func Run(path string, offset time.Duration) error {
	return RunWithObserver(path, offset, nil)
}

// RunWithObserver reports completed seeks on the player thread. The observer
// must return promptly and must not call Run or RunWithObserver recursively.
func RunWithObserver(path string, offset time.Duration, observer func(SeekStatus)) error {
	path, err := validateInput(path, offset)
	if err != nil {
		return err
	}
	playerMutex.Lock()
	defer playerMutex.Unlock()
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	hr, _, _ := coInitialize.Call(0, 2)
	if err = hresult("initialize COM", hr); err != nil {
		return err
	}
	defer func() { _, _, _ = coUninitialize.Call() }()
	s := &session{offset: int64(offset / (100 * time.Nanosecond)), onSeek: observer}
	s.callback.vtable = &cbVtable
	s.callback.refs.Store(1)
	active = s
	defer func() { active = nil }()
	if err = s.openWindow(); err != nil {
		return err
	}
	defer func() { s.closing = true; _, _, _ = destroyWindow.Call(s.hwnd) }()
	if err = s.openMedia(path); err != nil {
		s.close()
		return err
	}
	defer s.close()
	return s.loop()
}

func hresult(operation string, hr uintptr) error {
	if int32(uint32(hr)) < 0 {
		return fmt.Errorf("%s failed (HRESULT 0x%08X)", operation, uint32(hr))
	}
	return nil
}

//go:uintptrescapes
func method(object *nativeObject, index int, args ...uintptr) uintptr {
	values := append([]uintptr{uintptr(unsafe.Pointer(object))}, args...)
	result, _, _ := syscall.SyscallN(object.vtable[index], values...)
	runtime.KeepAlive(object)
	return result
}
func (s *session) close() {
	if s.player != nil {
		method(s.player, 38)
		method(s.player, 2)
		s.player = nil
	}
}
func (s *session) fail(err error) {
	if s.err == nil {
		s.err = err
		_, _, _ = postQuitMessage.Call(0)
	}
}
func (s *session) loop() error {
	var msg message
	for {
		result, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&msg)), 0, 0, 0)
		if int32(result) == -1 {
			return errors.New("player message loop failed")
		}
		if result == 0 {
			return s.err
		}
		_, _, _ = translateMessage.Call(uintptr(unsafe.Pointer(&msg)))
		_, _, _ = dispatchMessage.Call(uintptr(unsafe.Pointer(&msg)))
	}
}
