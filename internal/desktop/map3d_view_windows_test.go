//go:build windows

package desktop

import (
	"math"
	"testing"

	"github.com/egoist/mygo/ui"
)

func TestMap3DPixelSize(t *testing.T) {
	tests := []struct {
		name   string
		bounds ui.Rect
		scale  float32
		wantW  uint32
		wantH  uint32
	}{
		{"zero bounds", ui.Rect{}, 1.5, 0, 0},
		{"negative bounds", ui.Rect{W: -10, H: 100}, 1, 0, 0},
		{"zero scale", ui.Rect{W: 100, H: 50}, 0, 0, 0},
		{"integer scale", ui.Rect{W: 640, H: 360}, 2, 1280, 720},
		{"fractional scale rounding", ui.Rect{W: 700, H: 361}, 1.25, 875, 451},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			w, h := map3dPixelSize(tc.bounds, tc.scale)
			if w != tc.wantW || h != tc.wantH {
				t.Fatalf("map3dPixelSize(%+v, %v) = (%d, %d), want (%d, %d)", tc.bounds, tc.scale, w, h, tc.wantW, tc.wantH)
			}
		})
	}
}

func TestMap3DPointerAndScrollInput(t *testing.T) {
	a := &app{review: reviewState{map3d: newMap3DState()}}
	a.ensureSignals()
	cam := &a.review.map3d.camera
	startYaw, startDist := cam.yaw, cam.distance

	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerPress, Button: 0, X: 10, Y: 20}, 2)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerMove, Button: 0, X: 20, Y: 20}, 2)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerRelease, Button: 0, X: 20, Y: 20}, 2)
	if cam.yaw >= startYaw {
		t.Fatalf("orbit drag right should decrease yaw: start=%v got=%v", startYaw, cam.yaw)
	}
	if got := cam.yaw - startYaw; math.Abs(got-(-20*map3dOrbitStep)) > 1e-9 {
		t.Fatalf("orbit scaled delta = %v, want %v", got, -20*map3dOrbitStep)
	}

	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerPress, Button: 1, X: 10, Y: 10}, 1)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerMove, Button: 1, X: 25, Y: 20}, 1)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerCancel}, 1)
	if cam.follow {
		t.Fatal("right-button pan must disable follow mode")
	}

	if !a.handleMap3DScroll(ui.ScrollEvent{DY: -map3dScrollNotchDIP}) {
		t.Fatal("scroll event must be consumed")
	}
	if cam.distance >= startDist {
		t.Fatalf("negative DY (wheel up) should zoom in: start=%v got=%v", startDist, cam.distance)
	}
	a.handleMap3DScroll(ui.ScrollEvent{DY: map3dScrollNotchDIP})
	if math.Abs(cam.distance-startDist) > 1e-6 {
		t.Fatalf("equal opposite scrolls should restore distance: start=%v got=%v", startDist, cam.distance)
	}
}

func TestExpandMenuBounds(t *testing.T) {
	if got := expandMenuBounds(ui.Rect{}, reviewMenuMinWidth); got != (ui.Rect{}) {
		t.Fatalf("empty bounds = %+v, want zero rect", got)
	}
	narrow := expandMenuBounds(ui.Rect{X: 144, Y: 580, W: 32, H: 32}, reviewMenuMinWidth)
	wantNarrow := ui.Rect{X: 4, Y: 576, W: 176, H: 40}
	if narrow != wantNarrow {
		t.Fatalf("narrow menu bounds = %+v, want %+v", narrow, wantNarrow)
	}
	wide := expandMenuBounds(ui.Rect{X: 344, Y: 544, W: 192, H: 66}, reviewMenuMinWidth)
	wantWide := ui.Rect{X: 340, Y: 540, W: 200, H: 74}
	if wide != wantWide {
		t.Fatalf("wide menu bounds = %+v, want %+v", wide, wantWide)
	}
}
