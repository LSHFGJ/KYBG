//go:build windows

package desktop

import (
	"image"
	"unsafe"

	"github.com/egoist/mygo/ui"
	"golang.org/x/sys/windows"
)

const (
	winPWClientOnly        = 0x00000001
	winPWRenderFullContent = 0x00000002
	winBIRGB               = 0
	winDIBRGBColors        = 0
)

var (
	map3dGdi32 = windows.NewLazySystemDLL("gdi32.dll")

	procMap3DGetClientRect      = map3dUser32.NewProc("GetClientRect")
	procMap3DPrintWindow        = map3dUser32.NewProc("PrintWindow")
	procMap3DCreateCompatibleDC = map3dGdi32.NewProc("CreateCompatibleDC")
	procMap3DDeleteDC           = map3dGdi32.NewProc("DeleteDC")
	procMap3DCreateDIBSection   = map3dGdi32.NewProc("CreateDIBSection")
	procMap3DSelectObject       = map3dGdi32.NewProc("SelectObject")
	procMap3DDeleteObject       = map3dGdi32.NewProc("DeleteObject")
)

type winRect struct {
	Left, Top, Right, Bottom int32
}

type bitmapInfoHeader struct {
	biSize          uint32
	biWidth         int32
	biHeight        int32
	biPlanes        uint16
	biBitCount      uint16
	biCompression   uint32
	biSizeImage     uint32
	biXPelsPerMeter int32
	biYPelsPerMeter int32
	biClrUsed       uint32
	biClrImportant  uint32
}

type bitmapInfo struct {
	bmiHeader bitmapInfoHeader
	bmiColors [1]uint32
}

// captureParentClientRect snapshots a child viewport from the parent window's
// DWM-composited client surface so floating popovers never flash a black hole
// when the native D3D11 child HWND temporarily yields airspace.
func captureParentClientRect(parentHWND uintptr, crop map3dPixelRect) *ui.Bitmap {
	if parentHWND == 0 || crop.w <= 0 || crop.h <= 0 {
		return nil
	}
	cw, ch, ok := clientSize(parentHWND)
	if !ok {
		return nil
	}
	memDC, hBmp, bits := createTopDownDIB(cw, ch)
	if memDC == 0 {
		return nil
	}
	defer func() {
		_, _, _ = procMap3DDeleteObject.Call(hBmp)
		_, _, _ = procMap3DDeleteDC.Call(memDC)
	}()

	oldObj, _, _ := procMap3DSelectObject.Call(memDC, hBmp)
	defer func() { _, _, _ = procMap3DSelectObject.Call(memDC, oldObj) }()

	if printed, _, _ := procMap3DPrintWindow.Call(parentHWND, memDC, winPWClientOnly|winPWRenderFullContent); printed == 0 {
		return nil
	}
	img := copyBGRACropToNRGBA(unsafe.Slice((*byte)(bits), cw*ch*4), image.Pt(cw, ch), crop)
	if img == nil {
		return nil
	}
	return ui.NewBitmap(img)
}

func clientSize(hwnd uintptr) (int, int, bool) {
	var client winRect
	ok, _, _ := procMap3DGetClientRect.Call(hwnd, uintptr(unsafe.Pointer(&client)))
	cw, ch := int(client.Right-client.Left), int(client.Bottom-client.Top)
	return cw, ch, ok != 0 && cw > 0 && ch > 0
}

func createTopDownDIB(cw, ch int) (uintptr, uintptr, unsafe.Pointer) {
	memDC, _, _ := procMap3DCreateCompatibleDC.Call(0)
	if memDC == 0 {
		return 0, 0, nil
	}
	info := bitmapInfo{
		bmiHeader: bitmapInfoHeader{
			biSize:        uint32(unsafe.Sizeof(bitmapInfoHeader{})),
			biWidth:       int32(cw),
			biHeight:      -int32(ch), // top-down BGRA
			biPlanes:      1,
			biBitCount:    32,
			biCompression: winBIRGB,
		},
	}
	var bits unsafe.Pointer
	hBmp, _, _ := procMap3DCreateDIBSection.Call(
		memDC, uintptr(unsafe.Pointer(&info)), winDIBRGBColors,
		uintptr(unsafe.Pointer(&bits)), 0, 0,
	)
	if hBmp == 0 || bits == nil {
		_, _, _ = procMap3DDeleteDC.Call(memDC)
		return 0, 0, nil
	}
	return memDC, hBmp, bits
}

func copyBGRACropToNRGBA(bgra []byte, size image.Point, crop map3dPixelRect) *image.NRGBA {
	if size.X <= 0 || size.Y <= 0 || len(bgra) < size.X*size.Y*4 {
		return nil
	}
	x0 := max(0, min(int(crop.x), size.X))
	y0 := max(0, min(int(crop.y), size.Y))
	x1 := max(x0, min(int(crop.x+crop.w), size.X))
	y1 := max(y0, min(int(crop.y+crop.h), size.Y))
	w, h := x1-x0, y1-y0
	if w <= 0 || h <= 0 {
		return nil
	}
	dst := image.NewNRGBA(image.Rect(0, 0, w, h))
	srcStride := size.X * 4
	for row := range h {
		sRow := (y0+row)*srcStride + x0*4
		dRow := row * dst.Stride
		for col := range w {
			si := sRow + col*4
			di := dRow + col*4
			dst.Pix[di+0] = bgra[si+2]
			dst.Pix[di+1] = bgra[si+1]
			dst.Pix[di+2] = bgra[si+0]
			dst.Pix[di+3] = 255
		}
	}
	return dst
}
