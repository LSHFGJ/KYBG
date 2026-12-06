package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"syscall"
	"time"
	"unsafe"
)

var (
	user             = syscall.NewLazyDLL("user32.dll")
	gdi              = syscall.NewLazyDLL("gdi32.dll")
	kernel           = syscall.NewLazyDLL("kernel32.dll")
	registerClass    = user.NewProc("RegisterClassExW")
	createWindow     = user.NewProc("CreateWindowExW")
	defaultWindow    = user.NewProc("DefWindowProcW")
	showWindow       = user.NewProc("ShowWindow")
	isWindowVisible  = user.NewProc("IsWindowVisible")
	updateWindow     = user.NewProc("UpdateWindow")
	getMessage       = user.NewProc("GetMessageW")
	translateMessage = user.NewProc("TranslateMessage")
	dispatchMessage  = user.NewProc("DispatchMessageW")
	postQuit         = user.NewProc("PostQuitMessage")
	setTimer         = user.NewProc("SetTimer")
	invalidate       = user.NewProc("InvalidateRect")
	beginPaint       = user.NewProc("BeginPaint")
	endPaint         = user.NewProc("EndPaint")
	fillRect         = user.NewProc("FillRect")
	getClientRect    = user.NewProc("GetClientRect")
	getModule        = kernel.NewProc("GetModuleHandleW")
	createBrush      = gdi.NewProc("CreateSolidBrush")
	deleteObject     = gdi.NewProc("DeleteObject")
	setTextColor     = gdi.NewProc("SetTextColor")
	setBkMode        = gdi.NewProc("SetBkMode")
	textOut          = gdi.NewProc("TextOutW")
	state            appState
)

type windowClass struct {
	Size        uint32
	Style       uint32
	Proc        uintptr
	ClassExtra  int32
	WindowExtra int32
	Instance    uintptr
	Icon        uintptr
	Cursor      uintptr
	Background  uintptr
	Menu        *uint16
	Name        *uint16
	SmallIcon   uintptr
}
type point struct{ X, Y int32 }
type message struct {
	Window         uintptr
	Message        uint32
	WParam, LParam uintptr
	Time           uint32
	Point          point
	Private        uint32
}
type rect struct{ Left, Top, Right, Bottom int32 }
type paint struct {
	DC                 uintptr
	Erase              int32
	Rect               rect
	Restore, IncUpdate int32
	Reserved           [32]byte
}
type appState struct {
	role   string
	start  time.Time
	events *os.File
	seen   bool
	flash  bool
	err    error
}

func wide(s string) *uint16 {
	p, err := syscall.UTF16PtrFromString(s)
	if err != nil {
		panic(err)
	}
	return p
}
func check(ok uintptr, operation string) {
	if ok == 0 {
		panic(operation + " failed")
	}
}
func event(name string, elapsed int64) {
	_ = json.NewEncoder(state.events).Encode(map[string]any{"event": name, "elapsed_ms": elapsed})
}

func windowProc(hwnd uintptr, msg uint32, wparam, lparam uintptr) uintptr {
	switch msg {
	case 0x0002:
		event("closed", time.Since(state.start).Milliseconds())
		_, _, _ = postQuit.Call(0)
		return 0
	case 0x0113:
		ok, _, _ := invalidate.Call(hwnd, 0, 0)
		if ok == 0 {
			state.err = errors.New("InvalidateRect failed")
			_, _, _ = postQuit.Call(1)
		}
		return 0
	case 0x000f:
		if err := render(hwnd); err != nil {
			state.err = err
			_, _, _ = postQuit.Call(1)
		}
		return 0
	}
	r, _, _ := defaultWindow.Call(hwnd, uintptr(msg), wparam, lparam)
	return r
}

func create(role string) uintptr {
	class := "KYBGControlWindow"
	x := uintptr(760)
	if role == "target" {
		class = "UnrealWindow"
		x = 50
	}
	instance, _, _ := getModule.Call(0)
	wc := windowClass{Size: uint32(unsafe.Sizeof(windowClass{})), Proc: syscall.NewCallback(windowProc), Instance: instance, Name: wide(class)}
	ok, _, _ := registerClass.Call(uintptr(unsafe.Pointer(&wc)))
	check(ok, "RegisterClassExW")
	hwnd, _, _ := createWindow.Call(0, uintptr(unsafe.Pointer(wc.Name)), uintptr(unsafe.Pointer(wide("KYBG synthetic "+role))), 0x00cf0000, x, 80, 640, 360, 0, 0, instance, 0)
	check(hwnd, "CreateWindowExW")
	return hwnd
}

func main() {
	role := flag.String("role", "", "target or control")
	dir := flag.String("run-dir", "", "private output directory")
	flag.Parse()
	if (*role != "target" && *role != "control") || *dir == "" {
		fmt.Fprintln(os.Stderr, "usage: stimulus --role target|control --run-dir PATH")
		os.Exit(2)
	}
	if err := run(*role, *dir); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run(role, dir string) (err error) {
	runtime.LockOSThread()
	if err := os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	events, err := os.Create(filepath.Join(dir, role+"-events.jsonl"))
	if err != nil {
		return err
	}
	defer func() { err = errors.Join(err, events.Close()) }()
	state.role, state.events = role, events
	hwnd := create(role)
	sound, err := startAudio(role)
	if err != nil {
		return err
	}
	defer func() { err = errors.Join(err, sound.close()) }()
	state.start = sound.started
	_, _, _ = showWindow.Call(hwnd, 5) // The return value is the previous visibility state.
	ok, _, _ := updateWindow.Call(hwnd)
	check(ok, "UpdateWindow")
	if state.err != nil {
		return state.err
	}
	visible, _, _ := isWindowVisible.Call(hwnd)
	check(visible, "IsWindowVisible")
	timer, _, _ := setTimer.Call(hwnd, 1, 16, 0)
	check(timer, "SetTimer")
	flashMS, pulseMS := 0, 1000
	if role == "target" {
		flashMS = 160
		pulseMS = 160
	}
	oracle := map[string]any{"role": role, "pid": os.Getpid(), "hwnd": hwnd, "start_unix_ns": state.start.UnixNano(), "period_ms": 1000, "pulse_ms": pulseMS, "frequency_hz": sound.frequency, "flash_ms": flashMS, "audio_active": true, "window_visible": true, "audio_anchor": "waveOutWrite submission; device latency not measured"}
	data, err := json.Marshal(oracle)
	if err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(dir, role+"-ready.json"), data, 0600); err != nil {
		return err
	}
	event("ready", time.Since(state.start).Milliseconds())
	return messageLoop()
}

func messageLoop() error {
	var m message
	for {
		result, _, _ := getMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(result) < 0 {
			return errors.New("GetMessageW failed")
		}
		if result == 0 {
			break
		}
		_, _, _ = translateMessage.Call(uintptr(unsafe.Pointer(&m)))
		_, _, _ = dispatchMessage.Call(uintptr(unsafe.Pointer(&m)))
	}
	return state.err
}
