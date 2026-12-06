package main

import (
	"errors"
	"fmt"
	"math"
	"runtime"
	"syscall"
	"time"
	"unsafe"
)

var (
	winmm         = syscall.NewLazyDLL("winmm.dll")
	waveOpen      = winmm.NewProc("waveOutOpen")
	wavePrepare   = winmm.NewProc("waveOutPrepareHeader")
	waveWrite     = winmm.NewProc("waveOutWrite")
	wavePosition  = winmm.NewProc("waveOutGetPosition")
	waveReset     = winmm.NewProc("waveOutReset")
	waveUnprepare = winmm.NewProc("waveOutUnprepareHeader")
	waveClose     = winmm.NewProc("waveOutClose")
)

type waveFormat struct {
	Format, Channels   uint16
	Samples, Bytes     uint32
	Align, Bits, Extra uint16
}
type waveHeader struct {
	Data             *int16
	Length, Recorded uint32
	User             uintptr
	Flags, Loops     uint32
	Next, Reserved   uintptr
}
type audio struct {
	handle    uintptr
	header    waveHeader
	samples   []int16
	pin       runtime.Pinner
	frequency int
	started   time.Time
}
type waveTime struct {
	kind  uint32
	value [8]byte
}

func waveResult(code uintptr, name string) error {
	if code != 0 {
		return fmt.Errorf("%s: MMRESULT %d", name, code)
	}
	return nil
}
func startAudio(role string) (*audio, error) {
	a := &audio{frequency: 700, samples: make([]int16, 48000)}
	if role == "control" {
		a.frequency = 1300
	}
	sampleCount := 7680
	if role == "control" {
		sampleCount = len(a.samples)
	}
	for i := range sampleCount {
		amplitude := 1.0
		if role == "target" {
			const ramp = 384
			distance := min(i, sampleCount-1-i)
			if distance < ramp {
				amplitude = (1 - math.Cos(math.Pi*float64(distance)/ramp)) / 2
			}
		}
		a.samples[i] = int16(12000 * amplitude * math.Sin(2*math.Pi*float64(a.frequency)*float64(i)/48000))
	}
	format := waveFormat{Format: 1, Channels: 1, Samples: 48000, Bytes: 96000, Align: 2, Bits: 16}
	rc, _, _ := waveOpen.Call(uintptr(unsafe.Pointer(&a.handle)), 0xffffffff, uintptr(unsafe.Pointer(&format)), 0, 0, 0)
	if err := waveResult(rc, "waveOutOpen"); err != nil {
		return nil, err
	}
	a.header = waveHeader{Data: &a.samples[0], Length: uint32(len(a.samples) * 2), Flags: 12, Loops: 0xffffffff}
	a.pin.Pin(&a.samples[0])
	a.pin.Pin(&a.header)
	rc, _, _ = wavePrepare.Call(a.handle, uintptr(unsafe.Pointer(&a.header)), unsafe.Sizeof(a.header))
	if err := waveResult(rc, "waveOutPrepareHeader"); err != nil {
		closeRC, _, _ := waveClose.Call(a.handle)
		a.pin.Unpin()
		return nil, errors.Join(err, waveResult(closeRC, "waveOutClose"))
	}
	rc, _, _ = waveWrite.Call(a.handle, uintptr(unsafe.Pointer(&a.header)), unsafe.Sizeof(a.header))
	a.started = time.Now()
	if err := waveResult(rc, "waveOutWrite"); err != nil {
		return nil, errors.Join(err, a.close())
	}
	if err := a.waitForPlayback(); err != nil {
		return nil, errors.Join(err, a.close())
	}
	return a, nil
}
func (a *audio) waitForPlayback() error {
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		position := waveTime{kind: 2}
		rc, _, _ := wavePosition.Call(a.handle, uintptr(unsafe.Pointer(&position)), unsafe.Sizeof(position))
		if err := waveResult(rc, "waveOutGetPosition"); err != nil {
			return err
		}
		if (position.kind == 1 || position.kind == 2 || position.kind == 4) && (position.value[0] != 0 || position.value[1] != 0 || position.value[2] != 0 || position.value[3] != 0) {
			return nil
		}
		time.Sleep(10 * time.Millisecond)
	}
	return fmt.Errorf("waveOut playback did not advance")
}
func (a *audio) close() error {
	rc, _, _ := waveReset.Call(a.handle)
	if err := waveResult(rc, "waveOutReset"); err != nil {
		return err
	}
	rc, _, _ = waveUnprepare.Call(a.handle, uintptr(unsafe.Pointer(&a.header)), unsafe.Sizeof(a.header))
	if err := waveResult(rc, "waveOutUnprepareHeader"); err != nil {
		return err
	}
	rc, _, _ = waveClose.Call(a.handle)
	a.pin.Unpin()
	return waveResult(rc, "waveOutClose")
}
