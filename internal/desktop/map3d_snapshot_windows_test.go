//go:build windows

package desktop

import (
	"image"
	"image/color"
	"testing"
)

type pixelExpect struct {
	pt   image.Point
	want color.NRGBA
}

func assertNRGBAPixel(t *testing.T, img *image.NRGBA, exp pixelExpect) {
	t.Helper()
	if got := img.NRGBAAt(exp.pt.X, exp.pt.Y); got != exp.want {
		t.Fatalf("pixel (%d,%d) = %+v, want %+v", exp.pt.X, exp.pt.Y, got, exp.want)
	}
}

func TestCopyBGRACropToNRGBA(t *testing.T) {
	// 3x2 BGRA image: pixel (1,1) = B:10, G:20, R:30, A:0; pixel (2,1) = B:40, G:50, R:60, A:128.
	src := make([]byte, 3*2*4)
	setBGRA := func(x, y int, b, g, r, a byte) {
		i := (y*3 + x) * 4
		src[i], src[i+1], src[i+2], src[i+3] = b, g, r, a
	}
	setBGRA(1, 1, 10, 20, 30, 0)
	setBGRA(2, 1, 40, 50, 60, 128)

	img := copyBGRACropToNRGBA(src, image.Pt(3, 2), map3dPixelRect{x: 1, y: 1, w: 4, h: 3})
	if img == nil {
		t.Fatal("expected non-nil cropped image")
	}
	if img.Bounds() != image.Rect(0, 0, 2, 1) {
		t.Fatalf("got bounds %v, want (0,0)-(2,1)", img.Bounds())
	}
	assertNRGBAPixel(t, img, pixelExpect{image.Pt(0, 0), color.NRGBA{R: 30, G: 20, B: 10, A: 255}})
	assertNRGBAPixel(t, img, pixelExpect{image.Pt(1, 0), color.NRGBA{R: 60, G: 50, B: 40, A: 255}})
	if empty := copyBGRACropToNRGBA(src, image.Pt(3, 2), map3dPixelRect{x: 5, y: 5, w: 2, h: 2}); empty != nil {
		t.Fatalf("expected nil for out-of-bounds crop, got %+v", empty)
	}
}
