package calibration

import (
	"math"
	"testing"
)

func newTestRange(t *testing.T, drill DrillKind) *Range3D {
	t.Helper()
	r, err := NewRange3D(RangeConfig{
		Spec: DefaultPUBGSpec(), PlayerFOV: 95.0, EffectiveDPI: 800.0,
		BaseCmPer360: 35.0, VerticalMultiplier: 1.0, Scope: ScopeGeneral,
		WeaponID: "beryl", Drill: drill, Role: RoleBalanced, TrackingTargetSpeed: "sprint",
	})
	if err != nil {
		t.Fatalf("NewRange3D failed: %v", err)
	}
	return r
}

func TestRange3DProjection(t *testing.T) {
	r := newTestRange(t, DrillFreePractice)
	sx, sy, d, vis := r.ProjectPoint(0, eyeHeightM, 10, 1280, 720)
	if !vis || math.Abs(sx-640) > 1e-6 || math.Abs(sy-360) > 1e-6 || math.Abs(d-10) > 1e-6 {
		t.Fatalf("center projection wrong: (%v,%v) d=%v vis=%v", sx, sy, d, vis)
	}
	if _, _, _, ok := r.ProjectPoint(0, eyeHeightM, -5, 1280, 720); ok {
		t.Fatalf("point behind camera must not be visible")
	}
	edgeX := 10.0 * math.Tan(95.0*rangeDegToRad*0.5)
	if rx, _, _, ok := r.ProjectPoint(edgeX, eyeHeightM, 10, 1280, 720); !ok || math.Abs(rx-1280) > 1e-4 {
		t.Fatalf("right HFOV edge projection wrong: x=%v ok=%v", rx, ok)
	}
}

func TestRange3DOpticScalingAndScene(t *testing.T) {
	r := newTestRange(t, DrillFreePractice)
	hipX, _, _, _ := r.ProjectPoint(1.5, eyeHeightM, 15, 1280, 720)
	if err := r.SetScope(Scope4x); err != nil {
		t.Fatalf("SetScope failed: %v", err)
	}
	if scopeX, _, _, _ := r.ProjectPoint(1.5, eyeHeightM, 15, 1280, 720); scopeX <= hipX {
		t.Fatalf("4x scope must magnify off-center point: hip=%v 4x=%v", hipX, scopeX)
	}
	s := r.BuildScene(1280, 720)
	if s.ScopeVignette <= 0 || len(s.GridLines) < 5 || len(s.Targets) != 3 {
		t.Fatalf("unexpected scene: vignette=%v grids=%d targets=%d", s.ScopeVignette, len(s.GridLines), len(s.Targets))
	}
}

func TestRange3DFlickAndHitDetection(t *testing.T) {
	r := newTestRange(t, DrillFreePractice)
	if !r.ApplyRawSample(RawSample{LeftDown: true, DTUs: 1000}) {
		t.Fatalf("expected center shot to hit 30m target")
	}
	if r.BuildScene(1280, 720).HUD.HitCount != 1 {
		t.Fatalf("expected hit count 1")
	}
	if err := r.SetDrill(DrillFlickStaircase); err != nil {
		t.Fatalf("SetDrill failed: %v", err)
	}
	r.Step(0.30)
	r.ApplyRawSample(RawSample{DX: 200, LeftDown: true, DTUs: 1000})
	scene := r.BuildScene(1280, 720)
	if scene.HUD.TrialCount != 1 || scene.HUD.Bracket == nil {
		t.Fatalf("expected staircase trial recorded: %+v", scene.HUD)
	}
}

func TestRange3DDPIAndTracking(t *testing.T) {
	r := newTestRange(t, DrillDPIRuler)
	r.ApplyRawSample(RawSample{DX: 3150, DTUs: 1000})
	res, err := r.dpiSession.Finish()
	if err != nil || math.Abs(res.MeasuredDPI-800.1) > 0.2 {
		t.Fatalf("DPI drill failed: %v %+v", err, res)
	}
	if err := r.SetDrill(DrillTrackingStrafe); err != nil {
		t.Fatalf("SetDrill tracking failed: %v", err)
	}
	for i := 0; i < 12; i++ {
		r.Step(0.01)
		r.ApplyRawSample(RawSample{DTUs: 10000})
	}
	if r.BuildScene(1280, 720).HUD.Tracking == nil {
		t.Fatalf("expected tracking analysis populated")
	}
}

func TestRange3DRecoilBurst(t *testing.T) {
	r := newTestRange(t, DrillRecoilBurst)
	r.SetVerticalMultiplier(2.5)
	if r.cfg.VerticalMultiplier != MaxVerticalMultiplier {
		t.Fatalf("vertical multiplier must clamp to %v, got %v", MaxVerticalMultiplier, r.cfg.VerticalMultiplier)
	}
	r.ApplyRawSample(RawSample{LeftDown: true, DTUs: 1000})
	for i := 0; i < 20; i++ {
		r.Step(0.10)
		r.ApplyRawSample(RawSample{DY: 4, LeftDown: true, DTUs: 100000})
	}
	r.ApplyRawSample(RawSample{LeftDown: false, DTUs: 1000})
	hud := r.BuildScene(1280, 720).HUD
	if hud.Recoil == nil || hud.RecoilTierIndex < 1 {
		t.Fatalf("expected recoil burst tier finalized: %+v", hud)
	}
}
