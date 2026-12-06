package main

import (
	"errors"
	"fmt"
	"syscall"
	"time"
	"unsafe"
)

func render(hwnd uintptr) (err error) {
	var p paint
	dc, _, _ := beginPaint.Call(hwnd, uintptr(unsafe.Pointer(&p)))
	if dc == 0 {
		return errors.New("BeginPaint failed")
	}
	defer func() {
		ok, _, _ := endPaint.Call(hwnd, uintptr(unsafe.Pointer(&p)))
		if ok == 0 {
			err = errors.Join(err, errors.New("EndPaint failed"))
		}
	}()
	var area rect
	ok, _, _ := getClientRect.Call(hwnd, uintptr(unsafe.Pointer(&area)))
	if ok == 0 {
		return errors.New("GetClientRect failed")
	}
	elapsed := time.Since(state.start).Milliseconds()
	flash := updateFlash(elapsed)
	color, foreground := uintptr(0x101010), uintptr(0xffffff)
	if flash {
		color, foreground = 0xffffff, 0
	}
	if err := paintBackground(dc, &area, color); err != nil {
		return err
	}
	if err := paintMarker(dc, area, markerStyle{foreground, elapsed}); err != nil {
		return err
	}
	return paintLabel(dc, foreground, elapsed)
}

func updateFlash(elapsed int64) bool {
	flash := state.role == "target" && elapsed%1000 < 160
	if state.role == "target" && (!state.seen || state.flash != flash) {
		name := "flash_off"
		if flash {
			name = "flash_on"
		}
		event(name, elapsed)
		state.seen, state.flash = true, flash
	}
	return flash
}

type markerStyle struct {
	color   uintptr
	elapsed int64
}

func paintMarker(dc uintptr, area rect, style markerStyle) error {
	const markerSize, margin, travelMS = 16, 10, 2000
	travel := area.Right - area.Left - markerSize - 2*margin
	if travel <= 0 || area.Bottom-area.Top < 90 {
		return nil
	}
	phase := style.elapsed % (2 * travelMS)
	if phase > travelMS {
		phase = 2*travelMS - phase
	}
	x := area.Left + margin + int32(int64(travel)*phase/travelMS)
	marker := rect{Left: x, Top: area.Top + 60, Right: x + markerSize, Bottom: area.Top + 60 + markerSize}
	return paintBackground(dc, &marker, style.color)
}

func paintLabel(dc, foreground uintptr, elapsed int64) error {
	ok, _, _ := setBkMode.Call(dc, 1)
	if ok == 0 {
		return errors.New("SetBkMode failed")
	}
	previous, _, _ := setTextColor.Call(dc, foreground)
	if uint32(previous) == 0xffffffff {
		return errors.New("SetTextColor failed")
	}
	label := fmt.Sprintf("SYNTHETIC %s | cycle %06d | %04d ms", state.role, elapsed/1000, elapsed%1000)
	chars, _ := syscall.UTF16FromString(label)
	ok, _, _ = textOut.Call(dc, 24, 24, uintptr(unsafe.Pointer(&chars[0])), uintptr(len(chars)-1))
	if ok == 0 {
		return errors.New("TextOutW failed")
	}
	return nil
}

func paintBackground(dc uintptr, area *rect, color uintptr) (err error) {
	brush, _, _ := createBrush.Call(color)
	if brush == 0 {
		return errors.New("CreateSolidBrush failed")
	}
	defer func() {
		ok, _, _ := deleteObject.Call(brush)
		if ok == 0 {
			err = errors.Join(err, errors.New("DeleteObject failed"))
		}
	}()
	ok, _, _ := fillRect.Call(dc, uintptr(unsafe.Pointer(area)), brush)
	if ok == 0 {
		return errors.New("FillRect failed")
	}
	return nil
}
