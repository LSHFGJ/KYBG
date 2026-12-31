package rawinput

import (
	"errors"
	"runtime"
	"testing"
	"unsafe"
)

func TestDecodeMouseDeltaRelativeAndAbsolute(t *testing.T) {
	var tracker ButtonTracker
	sample, ok := DecodeMouseDelta(RawMousePacket{
		LastX: -12,
		LastY: 7,
		DTUs:  1000,
	}, &tracker)
	if !ok {
		t.Fatal("expected relative packet to be accepted")
	}
	if sample.DX != -12 || sample.DY != 7 || sample.DTUs != 1000 {
		t.Fatalf("unexpected sample: %+v", sample)
	}

	if _, ok := DecodeMouseDelta(RawMousePacket{
		Flags: MouseMoveAbsolute,
		LastX: 32768,
		LastY: 32768,
		DTUs:  1000,
	}, &tracker); ok {
		t.Fatal("expected absolute packet to be ignored")
	}
}

func TestDecodeMouseDeltaButtonTracking(t *testing.T) {
	var tracker ButtonTracker
	steps := []struct {
		name      string
		pkt       RawMousePacket
		wantLeft  bool
		wantRight bool
	}{
		{"left_down", RawMousePacket{ButtonFlags: RIMouseLeftButtonDown, LastX: 1}, true, false},
		{"right_down", RawMousePacket{ButtonFlags: RIMouseRightButtonDown, LastY: 2}, true, true},
		{"persisted", RawMousePacket{LastX: 3}, true, true},
		{"both_up", RawMousePacket{ButtonFlags: RIMouseLeftButtonUp | RIMouseRightButtonUp}, false, false},
	}
	for _, st := range steps {
		s, ok := DecodeMouseDelta(st.pkt, &tracker)
		if !ok || s.LeftDown != st.wantLeft || s.RightDown != st.wantRight {
			t.Fatalf("%s: got ok=%v left=%v right=%v, want left=%v right=%v",
				st.name, ok, s.LeftDown, s.RightDown, st.wantLeft, st.wantRight)
		}
	}
}

func TestDecodeMouseDeltaNilTracker(t *testing.T) {
	s, ok := DecodeMouseDelta(RawMousePacket{ButtonFlags: RIMouseLeftButtonDown, LastX: 4}, nil)
	if !ok || !s.LeftDown || s.RightDown || s.DX != 4 {
		t.Fatalf("unexpected nil-tracker sample: ok=%v sample=%+v", ok, s)
	}
}

func TestDecodeMouseDeltaWheelSign(t *testing.T) {
	var tracker ButtonTracker
	up, ok := DecodeMouseDelta(RawMousePacket{
		ButtonFlags: RIMouseWheel,
		ButtonData:  uint16(120),
	}, &tracker)
	if !ok || up.WheelDelta != 120 {
		t.Fatalf("expected +120 wheel delta, got ok=%v delta=%d", ok, up.WheelDelta)
	}

	neg := int16(-120)
	down, ok := DecodeMouseDelta(RawMousePacket{
		ButtonFlags: RIMouseWheel,
		ButtonData:  uint16(neg),
	}, &tracker)
	if !ok || down.WheelDelta != -120 {
		t.Fatalf("expected -120 wheel delta, got ok=%v delta=%d", ok, down.WheelDelta)
	}

	ignored, ok := DecodeMouseDelta(RawMousePacket{ButtonData: uint16(120)}, &tracker)
	if !ok || ignored.WheelDelta != 0 {
		t.Fatalf("expected 0 wheel delta without wheel flag, got ok=%v delta=%d", ok, ignored.WheelDelta)
	}
}

func TestComputeDTUs(t *testing.T) {
	cases := []struct {
		name string
		prev int64
		cur  int64
		freq int64
		want uint64
	}{
		{name: "normal_1ms", prev: 10_000, cur: 20_000, freq: 10_000_000, want: 1000},
		{name: "zero_freq", prev: 10, cur: 20, freq: 0, want: 0},
		{name: "negative_freq", prev: 10, cur: 20, freq: -100, want: 0},
		{name: "backwards_tick", prev: 200, cur: 100, freq: 1_000_000, want: 0},
		{name: "equal_tick", prev: 200, cur: 200, freq: 1_000_000, want: 0},
		{name: "capped_idle_gap", prev: 0, cur: 10_000_000, freq: 1_000_000, want: MaxDTUs},
		{name: "exact_cap", prev: 0, cur: 250_000, freq: 1_000_000, want: MaxDTUs},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if got := ComputeDTUs(tc.prev, tc.cur, tc.freq); got != tc.want {
				t.Fatalf("ComputeDTUs(%d, %d, %d) = %d, want %d", tc.prev, tc.cur, tc.freq, got, tc.want)
			}
		})
	}
}

func TestWin32ABILayoutAMD64(t *testing.T) {
	if unsafe.Sizeof(uintptr(0)) != 8 {
		t.Skip("amd64 layout verification requires 64-bit uintptr")
	}
	var dev rawInputDevice
	var hdr rawInputHeader
	var mouse rawMouse
	var raw rawInputMouse
	checks := []struct {
		name string
		got  uintptr
		want uintptr
	}{
		{"dev.size", unsafe.Sizeof(dev), 16},
		{"dev.Target", unsafe.Offsetof(dev.Target), 8},
		{"hdr.size", unsafe.Sizeof(hdr), 24},
		{"hdr.Device", unsafe.Offsetof(hdr.Device), 8},
		{"hdr.WParam", unsafe.Offsetof(hdr.WParam), 16},
		{"mouse.size", unsafe.Sizeof(mouse), 24},
		{"mouse.ButtonFlags", unsafe.Offsetof(mouse.ButtonFlags), 4},
		{"mouse.ButtonData", unsafe.Offsetof(mouse.ButtonData), 6},
		{"mouse.LastX", unsafe.Offsetof(mouse.LastX), 12},
		{"mouse.LastY", unsafe.Offsetof(mouse.LastY), 16},
		{"raw.size", unsafe.Sizeof(raw), 48},
		{"raw.Mouse", unsafe.Offsetof(raw.Mouse), 24},
	}
	for _, c := range checks {
		if c.got != c.want {
			t.Errorf("%s = %d, want %d", c.name, c.got, c.want)
		}
	}
}

func TestNonWindowsStub(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("non-Windows stub test")
	}
	ctrl, err := New(Config{HWND: 1})
	if !errors.Is(err, ErrUnsupported) || ctrl != nil {
		t.Fatalf("New() = (%v, %v), want (nil, ErrUnsupported)", ctrl, err)
	}
	var stub Controller
	if err := stub.Lock(); !errors.Is(err, ErrUnsupported) {
		t.Fatalf("Lock() = %v, want ErrUnsupported", err)
	}
	if stub.Locked() {
		t.Fatal("expected Locked() == false")
	}
	stub.Unlock("test")
	if err := stub.Close(); err != nil {
		t.Fatalf("Close() = %v, want nil", err)
	}
}
