package calibration

import (
	"math"
	"testing"
)

func TestFOVMath(t *testing.T) {
	vfov, err := VerticalFOVDeg(90.0, 16.0/9.0)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if math.Abs(vfov-58.72) > 0.2 {
		t.Fatalf("unexpected 16:9 VFOV for 90 HFOV: %v", vfov)
	}

	hfov8x, err := ScopeHorizontalFOVDeg(90.0, Scope8x)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if hfov8x >= 20.0 || hfov8x <= 10.0 {
		t.Fatalf("unexpected 8x HFOV: %v", hfov8x)
	}
}

func TestScopeZoomScaleMonotonicityAndModes(t *testing.T) {
	scopes := []ScopeType{
		ScopeGeneral, ScopeTargeting, ScopeIronRedDot,
		Scope2x, Scope3x, Scope4x, Scope6x, Scope8x, Scope15x,
	}
	for _, mode := range []MonitorDistanceMode{MonitorDistance0, MonitorDistance75, MonitorDistance100} {
		prev := 0.0
		for _, sc := range scopes {
			scale, err := ScopeZoomScale(90.0, sc, mode)
			if err != nil {
				t.Fatalf("mode %s scope %s failed: %v", mode, sc, err)
			}
			if scale <= prev {
				t.Fatalf("mode %s not strictly monotonic at %s: %v <= %v", mode, sc, scale, prev)
			}
			prev = scale
		}
	}

	// For a zoomed scope, MD100 < MD75 < MD0 in physical cm/360 scale.
	s0, _ := ScopeZoomScale(90.0, Scope8x, MonitorDistance0)
	s75, _ := ScopeZoomScale(90.0, Scope8x, MonitorDistance75)
	s100, _ := ScopeZoomScale(90.0, Scope8x, MonitorDistance100)
	if !(s100 < s75 && s75 < s0) {
		t.Fatalf("expected s100 < s75 < s0, got %v, %v, %v", s100, s75, s0)
	}
}

func TestSensRoundTripAndMigration(t *testing.T) {
	sens, err := CmPer360ToPUBGSens(30.0, 800)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	backCm, err := PUBGSensToCmPer360(sens, 800)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if math.Abs(backCm-30.0) > 0.25 {
		t.Fatalf("round-trip cm/360 drift too large: %v", backCm)
	}

	migrated, err := MigrateSensitivity(50.0, 800, 1600)
	if err != nil {
		t.Fatalf("migration failed: %v", err)
	}
	cmOld, _ := PUBGSensToCmPer360(50.0, 800)
	cmNew, _ := PUBGSensToCmPer360(migrated, 1600)
	if math.Abs(cmOld-cmNew) > 0.25 {
		t.Fatalf("cross-DPI cm/360 mismatch: old=%v new=%v", cmOld, cmNew)
	}
}

func TestBuildPUBGProfile(t *testing.T) {
	in := CalibrationInput{NominalDPI: 800, MeasuredDPI: 800, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 90}

	md0, err := BuildPUBGProfile(in, 30.0, MonitorDistance0)
	if err != nil {
		t.Fatalf("MD0 profile failed: %v", err)
	}
	if md0.General != md0.Scope8x || md0.Scope8x != md0.Scope15x {
		t.Fatalf("expected equal sliders under MD0, got %+v", md0)
	}

	md75, err := BuildPUBGProfile(in, 30.0, MonitorDistance75)
	if err != nil {
		t.Fatalf("MD75 profile failed: %v", err)
	}
	if !(md75.General < md75.Scope2x && md75.Scope2x < md75.Scope8x) {
		t.Fatalf("expected increasing sliders with zoom under MD75, got %+v", md75)
	}
}
