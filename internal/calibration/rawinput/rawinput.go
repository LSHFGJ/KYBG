// Package rawinput provides zero-anti-cheat-risk, foreground-only Win32
// WM_INPUT raw mouse capture for the KYBG Calibration Lab window.
package rawinput

import (
	"errors"

	"github.com/LSHFGJ/KYBG/internal/calibration"
)

var (
	// ErrUnsupported indicates foreground raw mouse capture is unavailable on this OS.
	ErrUnsupported = errors.New("rawinput: foreground raw mouse capture requires Windows")
	// ErrInvalidHWND indicates a missing or closed target window handle.
	ErrInvalidHWND = errors.New("rawinput: invalid window handle")
	// ErrNotForeground indicates cursor lock was requested while the target window is inactive.
	ErrNotForeground = errors.New("rawinput: target window is not foreground")
)

const (
	// MouseMoveAbsolute marks absolute-coordinate mouse packets, which are ignored.
	MouseMoveAbsolute uint16 = 0x0001

	// RIMouseLeftButtonDown indicates left mouse button press.
	RIMouseLeftButtonDown uint16 = 0x0001
	// RIMouseLeftButtonUp indicates left mouse button release.
	RIMouseLeftButtonUp uint16 = 0x0002
	// RIMouseRightButtonDown indicates right mouse button press.
	RIMouseRightButtonDown uint16 = 0x0004
	// RIMouseRightButtonUp indicates right mouse button release.
	RIMouseRightButtonUp uint16 = 0x0008
	// RIMouseWheel indicates signed vertical wheel delta in ButtonData.
	RIMouseWheel uint16 = 0x0400

	// MaxDTUs caps extreme idle intervals between consecutive raw mouse samples.
	MaxDTUs uint64 = 250_000
)

// Config configures a foreground raw mouse capture Controller.
type Config struct {
	HWND      uintptr
	OnSample  func(calibration.RawSample)
	OnRelease func(reason string)
}

// RawMousePacket holds decoded Win32 RAWMOUSE fields for one WM_INPUT event.
type RawMousePacket struct {
	Flags       uint16
	ButtonFlags uint16
	ButtonData  uint16
	LastX       int32
	LastY       int32
	DTUs        uint64
}

// ButtonTracker maintains left and right mouse button pressed state across events.
type ButtonTracker struct {
	LeftDown  bool
	RightDown bool
}

// Apply updates button pressed state from Win32 RAWMOUSE usButtonFlags.
func (b *ButtonTracker) Apply(buttonFlags uint16) {
	if buttonFlags&RIMouseLeftButtonDown != 0 {
		b.LeftDown = true
	}
	if buttonFlags&RIMouseLeftButtonUp != 0 {
		b.LeftDown = false
	}
	if buttonFlags&RIMouseRightButtonDown != 0 {
		b.RightDown = true
	}
	if buttonFlags&RIMouseRightButtonUp != 0 {
		b.RightDown = false
	}
}

// DecodeMouseDelta converts a relative RawMousePacket into a calibration.RawSample.
// Absolute-coordinate packets are ignored and return ok == false.
func DecodeMouseDelta(pkt RawMousePacket, buttons *ButtonTracker) (calibration.RawSample, bool) {
	if pkt.Flags&MouseMoveAbsolute != 0 {
		return calibration.RawSample{}, false
	}
	var local ButtonTracker
	tracker := buttons
	if tracker == nil {
		tracker = &local
	}
	tracker.Apply(pkt.ButtonFlags)

	var wheel int16
	if pkt.ButtonFlags&RIMouseWheel != 0 {
		wheel = int16(pkt.ButtonData)
	}
	return calibration.RawSample{
		DX:         pkt.LastX,
		DY:         pkt.LastY,
		DTUs:       pkt.DTUs,
		LeftDown:   tracker.LeftDown,
		RightDown:  tracker.RightDown,
		WheelDelta: wheel,
	}, true
}

// ComputeDTUs computes elapsed microseconds between QPC ticks, clamped safely.
func ComputeDTUs(prevTick, curTick, freq int64) uint64 {
	if freq <= 0 || curTick <= prevTick {
		return 0
	}
	us := float64(curTick-prevTick) * 1_000_000 / float64(freq)
	if us >= float64(MaxDTUs) {
		return MaxDTUs
	}
	return uint64(us)
}

// rawInputDevice mirrors Win32 RAWINPUTDEVICE (16 bytes on amd64).
type rawInputDevice struct {
	UsagePage uint16
	Usage     uint16
	Flags     uint32
	Target    uintptr
}

// rawInputHeader mirrors Win32 RAWINPUTHEADER (24 bytes on amd64).
type rawInputHeader struct {
	Type   uint32
	Size   uint32
	Device uintptr
	WParam uintptr
}

// rawMouse mirrors Win32 RAWMOUSE with explicit union alignment padding (24 bytes).
type rawMouse struct {
	Flags            uint16
	Pad              uint16
	ButtonFlags      uint16
	ButtonData       uint16
	RawButtons       uint32
	LastX            int32
	LastY            int32
	ExtraInformation uint32
}

// rawInputMouse mirrors the mouse variant of Win32 RAWINPUT (48 bytes on amd64).
type rawInputMouse struct {
	Header rawInputHeader
	Mouse  rawMouse
}
