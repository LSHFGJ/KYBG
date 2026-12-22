//go:build windows

package desktop

import "unsafe"

type paintStruct struct {
	hdc         uintptr
	fErase      int32
	rcPaint     [4]int32
	fRestore    int32
	fIncUpdate  int32
	rgbReserved [32]byte
}

func map3dWndProc(hwnd, msg, wParam, lParam uintptr) uintptr {
	raw, ok := map3dHostMap.Load(hwnd)
	if !ok {
		ret, _, _ := procMap3DDefWindowProcW.Call(hwnd, msg, wParam, lParam)
		return ret
	}
	host := raw.(*map3dHWNDHost)
	if handled, result := host.handleMessage(msg, wParam, lParam); handled {
		return result
	}
	ret, _, _ := procMap3DDefWindowProcW.Call(hwnd, msg, wParam, lParam)
	return ret
}

func (h *map3dHWNDHost) handleMessage(msg, wParam, lParam uintptr) (bool, uintptr) {
	switch msg {
	case winWMEraseBkgnd:
		return true, 1
	case winWMPaint:
		var ps paintStruct
		_, _, _ = procMap3DBeginPaint.Call(h.hwnd, uintptr(unsafe.Pointer(&ps)))
		_, _, _ = procMap3DEndPaint.Call(h.hwnd, uintptr(unsafe.Pointer(&ps)))
		return true, 0
	case winWMLButtonDown, winWMRButtonDown, winWMMButtonDown:
		h.startDrag(msg, lParam)
		return true, 0
	case winWMMouseMove:
		h.moveDrag(lParam)
		return true, 0
	case winWMLButtonUp, winWMRButtonUp, winWMMButtonUp:
		h.endDrag(msg, lParam)
		return true, 0
	case winWMCaptureChanged:
		h.drag = map3dDragNone
		return true, 0
	case winWMMouseWheel:
		h.wheelZoom(wParam)
		return true, 0
	default:
		return false, 0
	}
}

func (h *map3dHWNDHost) startDrag(msg, lParam uintptr) {
	if msg == winWMLButtonDown {
		h.drag = map3dDragOrbit
	} else {
		h.drag = map3dDragPan
	}
	h.lastX, h.lastY = map3DPoint(lParam)
	if msg == winWMRButtonDown {
		h.rightDownX, h.rightDownY = h.lastX, h.lastY
		h.rightDragged = false
	}
	_, _, _ = procMap3DSetCapture.Call(h.hwnd)
}

func (h *map3dHWNDHost) moveDrag(lParam uintptr) {
	if h.drag == map3dDragNone || h.camera == nil {
		return
	}
	x, y := map3DPoint(lParam)
	dx, dy := x-h.lastX, y-h.lastY
	h.lastX, h.lastY = x, y
	if h.drag == map3dDragPan && !h.rightDragged {
		if absInt(x-h.rightDownX) > 3 || absInt(y-h.rightDownY) > 3 {
			h.rightDragged = true
		}
	}
	if dx == 0 && dy == 0 {
		return
	}
	if h.drag == map3dDragOrbit {
		h.camera.orbit(dx, dy)
	} else {
		h.camera.pan(dx, dy)
	}
	if h.onInput != nil {
		h.onInput()
	}
}

func (h *map3dHWNDHost) endDrag(msg, lParam uintptr) {
	if h.drag == map3dDragNone {
		return
	}
	wasRightClick := msg == winWMRButtonUp && !h.rightDragged
	h.drag = map3dDragNone
	h.rightDragged = false
	_, _, _ = procMap3DReleaseCapture.Call()
	if wasRightClick && h.onContextMenu != nil {
		x, y := map3DPoint(lParam)
		h.onContextMenu(x, y)
	}
}

func absInt(v int) int {
	if v < 0 {
		return -v
	}
	return v
}

func (h *map3dHWNDHost) wheelZoom(wParam uintptr) {
	if h.camera == nil {
		return
	}
	delta := int(int16(uint16(wParam >> 16)))
	if delta == 0 {
		return
	}
	h.camera.zoom(delta)
	if h.onInput != nil {
		h.onInput()
	}
}

func map3DPoint(lParam uintptr) (int, int) {
	x := int(int16(uint16(lParam & 0xffff)))
	y := int(int16(uint16((lParam >> 16) & 0xffff)))
	return x, y
}
