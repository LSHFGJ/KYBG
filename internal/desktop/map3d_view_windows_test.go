//go:build windows

package desktop

import (
	"math"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/egoist/mygo/native"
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

func TestMap3DSignalIsolation(t *testing.T) {
	a := &app{review: reviewState{map3d: newMap3DState()}}
	a.ensureSignals()
	mapRev0 := a.sig.map3d.Peek()
	frameRev0 := a.sig.map3dFrame.Peek()

	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerPress, Button: 0, X: 0, Y: 0}, 1)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerMove, Button: 0, X: 10, Y: 5}, 1)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerRelease, Button: 0, X: 10, Y: 5}, 1)
	if a.sig.map3d.Peek() != mapRev0 || a.sig.map3dFrame.Peek() != frameRev0+2 {
		t.Fatalf("orbit drag: map3d=%d frame=%d", a.sig.map3d.Peek()-mapRev0, a.sig.map3dFrame.Peek()-frameRev0)
	}

	a.handleMap3DScroll(ui.ScrollEvent{DY: -map3dScrollNotchDIP})
	if a.sig.map3d.Peek() != mapRev0 || a.sig.map3dFrame.Peek() != frameRev0+3 {
		t.Fatalf("scroll: map3d=%d frame=%d", a.sig.map3d.Peek()-mapRev0, a.sig.map3dFrame.Peek()-frameRev0)
	}

	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerPress, Button: 2, X: 0, Y: 0}, 1)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerMove, Button: 2, X: 10, Y: 0}, 1)
	if a.sig.map3d.Peek() != mapRev0+1 || a.sig.map3dFrame.Peek() != frameRev0+3 {
		t.Fatalf("first pan disabling follow: map3d=%d frame=%d", a.sig.map3d.Peek()-mapRev0, a.sig.map3dFrame.Peek()-frameRev0)
	}
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerMove, Button: 2, X: 20, Y: 0}, 1)
	if a.sig.map3d.Peek() != mapRev0+1 || a.sig.map3dFrame.Peek() != frameRev0+4 {
		t.Fatalf("subsequent pan: map3d=%d frame=%d", a.sig.map3d.Peek()-mapRev0, a.sig.map3dFrame.Peek()-frameRev0)
	}
}

func TestMap3DSharedPoolCache(t *testing.T) {
	m := newMap3DState()
	calls := 0
	share := func(uintptr) *native.SharedTexture {
		calls++
		return new(native.SharedTexture)
	}
	s1 := m.lookupOrShareTexture(map3d.Shared{Handle: 1, Width: 800, Height: 600, Generation: 1}, share)
	s2 := m.lookupOrShareTexture(map3d.Shared{Handle: 2, Width: 800, Height: 600, Generation: 2}, share)
	if s1 == s2 || calls != 2 {
		t.Fatalf("expected two distinct shared textures, calls=%d", calls)
	}
	if got := m.lookupOrShareTexture(map3d.Shared{Handle: 1, Width: 800, Height: 600, Generation: 1}, share); got != s1 || calls != 2 {
		t.Fatalf("expected cache hit for gen 1, calls=%d", calls)
	}
	m.lookupOrShareTexture(map3d.Shared{Handle: 3, Width: 1024, Height: 768, Generation: 3}, share)
	if len(m.sharedPool) != 1 || calls != 3 {
		t.Fatalf("expected pool reset on dimension change, len=%d calls=%d", len(m.sharedPool), calls)
	}
}

func TestMap3DResizeDebounce(t *testing.T) {
	m := newMap3DState()
	t0 := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	steps := []struct {
		name      string
		setPixels bool
		w, h      uint32
		at        time.Time
		wantW     uint32
		wantH     uint32
		wantDo    bool
		wantWait  bool
	}{
		{"initial", false, 800, 600, t0, 800, 600, true, false},
		{"debounce start", true, 900, 700, t0, 800, 600, false, true},
		{"debounce wait", false, 900, 700, t0.Add(20 * time.Millisecond), 800, 600, false, true},
		{"debounce elapsed", false, 900, 700, t0.Add(map3dResizeDebounce), 900, 700, true, false},
	}
	for _, tc := range steps {
		if tc.setPixels {
			m.pixelW, m.pixelH = 800, 600
		}
		gotW, gotH, doResize, wait := m.pendingResizeTarget(tc.w, tc.h, tc.at)
		if gotW != tc.wantW || gotH != tc.wantH || doResize != tc.wantDo || wait != tc.wantWait {
			t.Fatalf("%s: got (%d,%d,%v,%v), want (%d,%d,%v,%v)", tc.name, gotW, gotH, doResize, wait, tc.wantW, tc.wantH, tc.wantDo, tc.wantWait)
		}
	}
}

func TestMap3DAdaptiveSSAODrag(t *testing.T) {
	a := &app{review: reviewState{map3d: newMap3DState()}}
	a.ensureSignals()
	m := &a.review.map3d
	t0 := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)

	if m.camera.buildCamera(800, 600).Effects&map3d.EffectSSAO == 0 {
		t.Fatal("default camera must include EffectSSAO")
	}

	frameRev := a.sig.map3dFrame.Peek()
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerPress, Button: 0, X: 0, Y: 0}, 1)
	if !m.isInteractiveSSAO(t0) || m.needsSSAOSettleTick(t0) {
		t.Fatalf("during drag: interactive=%v tick=%v", m.isInteractiveSSAO(t0), m.needsSSAOSettleTick(t0))
	}
	dragCam := m.camera.buildCameraInteractive(800, 600, m.isInteractiveSSAO(t0))
	wantMask := map3d.EffectCrease | map3d.EffectBasemap
	if dragCam.Effects&map3d.EffectSSAO != 0 || !m.camera.ssao || dragCam.Effects&wantMask != wantMask {
		t.Fatalf("drag camera mismatch: effects=0x%x ssao=%v", dragCam.Effects, m.camera.ssao)
	}

	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerRelease, Button: 0, X: 0, Y: 0}, 1)
	restCam := m.camera.buildCameraInteractive(800, 600, m.isInteractiveSSAO(t0))
	if m.isInteractiveSSAO(t0) || a.sig.map3dFrame.Peek() != frameRev+1 || restCam.Effects&map3d.EffectSSAO == 0 {
		t.Fatalf("after release: interactive=%v frame=%d effects=0x%x", m.isInteractiveSSAO(t0), a.sig.map3dFrame.Peek()-frameRev, restCam.Effects)
	}
}

func TestMap3DAdaptiveSSAODragDisabled(t *testing.T) {
	a := &app{review: reviewState{map3d: newMap3DState()}}
	a.ensureSignals()
	a.review.map3d.camera.ssao = false
	frameRev := a.sig.map3dFrame.Peek()
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerPress, Button: 0, X: 0, Y: 0}, 1)
	a.handleMap3DPointer(ui.PointerEvent{Kind: ui.PointerCancel}, 1)
	if a.sig.map3dFrame.Peek() != frameRev {
		t.Fatalf("drag release with SSAO disabled must not wake frame loop: delta=%d", a.sig.map3dFrame.Peek()-frameRev)
	}
}

func TestMap3DAdaptiveSSAOScrollGrace(t *testing.T) {
	a := &app{review: reviewState{map3d: newMap3DState()}}
	a.ensureSignals()
	m := &a.review.map3d
	t0 := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)

	m.markScrollInteractive(t0)
	beforeGrace := t0.Add(map3dInteractiveSSAOGrace - time.Millisecond)
	if !m.isInteractiveSSAO(beforeGrace) || !m.needsSSAOSettleTick(beforeGrace) {
		t.Fatalf("before grace expires: interactive=%v tick=%v", m.isInteractiveSSAO(beforeGrace), m.needsSSAOSettleTick(beforeGrace))
	}
	if cam := m.camera.buildCameraInteractive(800, 600, m.isInteractiveSSAO(beforeGrace)); cam.Effects&map3d.EffectSSAO != 0 {
		t.Fatalf("during scroll grace EffectSSAO must be suppressed: effects=0x%x", cam.Effects)
	}

	atGrace := t0.Add(map3dInteractiveSSAOGrace)
	if m.isInteractiveSSAO(atGrace) || m.needsSSAOSettleTick(atGrace) {
		t.Fatalf("at grace boundary: interactive=%v tick=%v", m.isInteractiveSSAO(atGrace), m.needsSSAOSettleTick(atGrace))
	}
	if cam := m.camera.buildCameraInteractive(800, 600, m.isInteractiveSSAO(atGrace)); cam.Effects&map3d.EffectSSAO == 0 {
		t.Fatalf("after scroll grace EffectSSAO must be restored: effects=0x%x", cam.Effects)
	}

	m.camera.ssao = false
	if m.needsSSAOSettleTick(beforeGrace) {
		t.Fatal("needsSSAOSettleTick must be false when SSAO toggle is off")
	}

	beforeScroll := time.Now()
	a.handleMap3DScroll(ui.ScrollEvent{DY: -map3dScrollNotchDIP})
	if m.ssaoSettleAt.Before(beforeScroll.Add(map3dInteractiveSSAOGrace)) {
		t.Fatalf("handleMap3DScroll must schedule settle grace: settleAt=%v before=%v", m.ssaoSettleAt, beforeScroll)
	}
}
