//go:build windows

package rawinput

import (
	"fmt"
	"sync"
	"sync/atomic"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

const (
	hidUsagePageGeneric, hidUsageGenericMouse uint16  = 0x01, 0x02
	ridevForeground, ridevRemove              uint32  = 0x00000000, 0x00000001 // Foreground-only; never background sink.
	ridInput, rimTypeMouse                    uint32  = 0x10000003, 0
	wmActivate, wmKillFocus, wmNCDestroy      uintptr = 0x0006, 0x0008, 0x0082
	wmInput, wmKeyDown, waInactive, vkEscape  uintptr = 0x00FF, 0x0100, 0, 0x1B
)

var (
	user32                        = windows.NewLazySystemDLL("user32.dll")
	comctl32                      = windows.NewLazySystemDLL("comctl32.dll")
	kernel32                      = windows.NewLazySystemDLL("kernel32.dll")
	procRegisterRawInputDevices   = user32.NewProc("RegisterRawInputDevices")
	procGetRawInputData           = user32.NewProc("GetRawInputData")
	procGetForegroundWindow       = user32.NewProc("GetForegroundWindow")
	procGetClientRect             = user32.NewProc("GetClientRect")
	procClientToScreen            = user32.NewProc("ClientToScreen")
	procClipCursor                = user32.NewProc("ClipCursor")
	procShowCursor                = user32.NewProc("ShowCursor")
	procSetWindowSubclass         = comctl32.NewProc("SetWindowSubclass")
	procDefSubclassProc           = comctl32.NewProc("DefSubclassProc")
	procRemoveWindowSubclass      = comctl32.NewProc("RemoveWindowSubclass")
	procQueryPerformanceFrequency = kernel32.NewProc("QueryPerformanceFrequency")
	procQueryPerformanceCounter   = kernel32.NewProc("QueryPerformanceCounter")
	subclassOnce                  sync.Once
	subclassCallback              uintptr
	controllers                   sync.Map
	nextSubclassID                atomic.Uintptr
)

type winRect struct{ Left, Top, Right, Bottom int32 }
type winPoint struct{ X, Y int32 }
type winMsg struct{ hwnd, uMsg, wParam, lParam uintptr }

// Controller manages foreground-only WM_INPUT raw mouse capture for one HWND.
type Controller struct {
	cfg                          Config
	subclassID                   uintptr
	freq                         int64
	mu                           sync.Mutex
	locked, closed, cursorHidden bool
	prevTick                     int64
	buttons                      ButtonTracker
}

// New installs a window subclass and registers foreground raw mouse input for cfg.HWND.
func New(cfg Config) (*Controller, error) {
	if cfg.HWND == 0 {
		return nil, ErrInvalidHWND
	}
	freq, err := queryQPF()
	if err != nil {
		return nil, err
	}
	subclassOnce.Do(func() { subclassCallback = syscall.NewCallback(subclassProc) })
	id := nextSubclassID.Add(1)
	ctrl := &Controller{cfg: cfg, subclassID: id, freq: freq}
	controllers.Store(id, ctrl)
	if err := setSubclass(cfg.HWND, id, true); err != nil {
		controllers.Delete(id)
		return nil, err
	}
	if err := callRawInputDevice(ridevForeground, cfg.HWND); err != nil {
		_ = setSubclass(cfg.HWND, id, false)
		controllers.Delete(id)
		return nil, err
	}
	return ctrl, nil
}

// Lock clips and hides the cursor while the target window is foreground.
func (c *Controller) Lock() error {
	if c == nil {
		return ErrInvalidHWND
	}
	if fg, _, _ := procGetForegroundWindow.Call(); fg != c.cfg.HWND {
		return ErrNotForeground
	}
	rc, err := clientScreenRect(c.cfg.HWND)
	if err != nil {
		return err
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	if c.closed {
		return ErrInvalidHWND
	}
	if c.locked {
		c.prevTick = queryQPC()
		return nil
	}
	if r1, _, callErr := procClipCursor.Call(uintptr(unsafe.Pointer(&rc))); r1 == 0 {
		return fmt.Errorf("rawinput: clip cursor: %w", callErr)
	}
	_, _, _ = procShowCursor.Call(0)
	c.cursorHidden = true
	c.locked = true
	c.prevTick = queryQPC()
	c.buttons = ButtonTracker{}
	return nil
}

// Unlock restores cursor clipping and visibility, firing OnRelease once.
func (c *Controller) Unlock(reason string) {
	if c == nil {
		return
	}
	c.mu.Lock()
	if !c.locked {
		c.mu.Unlock()
		return
	}
	c.locked = false
	wasHidden := c.cursorHidden
	c.cursorHidden = false
	c.prevTick = 0
	onRelease := c.cfg.OnRelease
	_, _, _ = procClipCursor.Call(0)
	if wasHidden {
		_, _, _ = procShowCursor.Call(1)
	}
	c.mu.Unlock()
	if onRelease != nil {
		onRelease(reason)
	}
}

// Locked reports whether raw mouse cursor lock is currently active.
func (c *Controller) Locked() bool {
	if c == nil {
		return false
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.locked
}

// Close unlocks the cursor, unregisters raw input, and removes the window subclass.
func (c *Controller) Close() error {
	if c == nil {
		return nil
	}
	c.mu.Lock()
	if c.closed {
		c.mu.Unlock()
		return nil
	}
	c.closed = true
	hwnd, id := c.cfg.HWND, c.subclassID
	c.mu.Unlock()
	c.Unlock("close")
	unregErr := callRawInputDevice(ridevRemove, 0)
	subErr := setSubclass(hwnd, id, false)
	controllers.Delete(id)
	if unregErr != nil {
		return unregErr
	}
	return subErr
}

func (c *Controller) handleMessage(msg winMsg) uintptr {
	switch msg.uMsg {
	case wmInput:
		c.handleRawInput(msg)
	case wmKillFocus:
		c.Unlock("kill_focus")
	case wmActivate:
		if msg.wParam&0xFFFF == waInactive {
			c.Unlock("inactive")
		}
	case wmKeyDown:
		if msg.wParam == vkEscape {
			c.Unlock("escape")
		}
	case wmNCDestroy:
		_ = c.Close()
	}
	return defSubclassProc(msg)
}

func (c *Controller) handleRawInput(msg winMsg) {
	if !c.Locked() {
		return
	}
	if fg, _, _ := procGetForegroundWindow.Call(); fg != msg.hwnd {
		c.Unlock("foreground_lost")
		return
	}
	raw, ok := readRawMouse(msg.lParam)
	if !ok {
		return
	}
	curTick := queryQPC()
	c.mu.Lock()
	if !c.locked {
		c.mu.Unlock()
		return
	}
	dtUs := ComputeDTUs(c.prevTick, curTick, c.freq)
	c.prevTick = curTick
	sample, valid := DecodeMouseDelta(RawMousePacket{
		Flags: raw.Mouse.Flags, ButtonFlags: raw.Mouse.ButtonFlags, ButtonData: raw.Mouse.ButtonData,
		LastX: raw.Mouse.LastX, LastY: raw.Mouse.LastY, DTUs: dtUs,
	}, &c.buttons)
	onSample := c.cfg.OnSample
	c.mu.Unlock()
	if valid && onSample != nil {
		onSample(sample)
	}
}

func subclassProc(hwnd, uMsg, wParam, lParam, subclassID, _ uintptr) uintptr {
	msg := winMsg{hwnd: hwnd, uMsg: uMsg, wParam: wParam, lParam: lParam}
	v, ok := controllers.Load(subclassID)
	if !ok {
		return defSubclassProc(msg)
	}
	return v.(*Controller).handleMessage(msg)
}

func setSubclass(hwnd, id uintptr, install bool) error {
	r1, err := uintptr(0), error(nil)
	if install {
		r1, _, err = procSetWindowSubclass.Call(hwnd, subclassCallback, id, 0)
	} else {
		r1, _, err = procRemoveWindowSubclass.Call(hwnd, subclassCallback, id)
	}
	if r1 == 0 {
		return fmt.Errorf("rawinput: update window subclass (install=%v): %w", install, err)
	}
	return nil
}

func defSubclassProc(msg winMsg) uintptr {
	r1, _, _ := procDefSubclassProc.Call(msg.hwnd, msg.uMsg, msg.wParam, msg.lParam)
	return r1
}

func callRawInputDevice(flags uint32, target uintptr) error {
	dev := rawInputDevice{UsagePage: hidUsagePageGeneric, Usage: hidUsageGenericMouse, Flags: flags, Target: target}
	if r1, _, err := procRegisterRawInputDevices.Call(uintptr(unsafe.Pointer(&dev)), 1, unsafe.Sizeof(dev)); r1 == 0 {
		return fmt.Errorf("rawinput: register raw input device: %w", err)
	}
	return nil
}

func readRawMouse(hRawInput uintptr) (rawInputMouse, bool) {
	var raw rawInputMouse
	size := uint32(unsafe.Sizeof(raw))
	r1, _, _ := procGetRawInputData.Call(hRawInput, uintptr(ridInput), uintptr(unsafe.Pointer(&raw)), uintptr(unsafe.Pointer(&size)), unsafe.Sizeof(raw.Header))
	if r1 == ^uintptr(0) || r1 < unsafe.Sizeof(raw.Header) || raw.Header.Type != rimTypeMouse {
		return rawInputMouse{}, false
	}
	return raw, true
}

func clientScreenRect(hwnd uintptr) (winRect, error) {
	var rc winRect
	if r1, _, err := procGetClientRect.Call(hwnd, uintptr(unsafe.Pointer(&rc))); r1 == 0 {
		return winRect{}, fmt.Errorf("rawinput: get client rect: %w", err)
	}
	tl, br := winPoint{X: rc.Left, Y: rc.Top}, winPoint{X: rc.Right, Y: rc.Bottom}
	if r1, _, err := procClientToScreen.Call(hwnd, uintptr(unsafe.Pointer(&tl))); r1 == 0 {
		return winRect{}, fmt.Errorf("rawinput: client to screen: %w", err)
	}
	if r1, _, err := procClientToScreen.Call(hwnd, uintptr(unsafe.Pointer(&br))); r1 == 0 {
		return winRect{}, fmt.Errorf("rawinput: client to screen: %w", err)
	}
	cx, cy := (tl.X+br.X)/2, (tl.Y+br.Y)/2
	return winRect{Left: cx - 1, Top: cy - 1, Right: cx + 1, Bottom: cy + 1}, nil
}

func queryQPF() (int64, error) {
	var freq int64
	if r1, _, err := procQueryPerformanceFrequency.Call(uintptr(unsafe.Pointer(&freq))); r1 == 0 || freq <= 0 {
		return 0, fmt.Errorf("rawinput: query performance frequency: %w", err)
	}
	return freq, nil
}

func queryQPC() (tick int64) {
	_, _, _ = procQueryPerformanceCounter.Call(uintptr(unsafe.Pointer(&tick)))
	return tick
}
