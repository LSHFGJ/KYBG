package calibration

import (
	"errors"
	"math"
	"testing"
)

func almostEqual(a, b, tol float64) bool {
	return math.Abs(a-b) <= tol
}

func TestSliderLCConversions(t *testing.T) {
	spec := DefaultPUBGSpec()
	cases := []struct {
		slider float64
		wantLC float64
	}{
		{0, 0.002},
		{50, 0.02},
		{100, 0.2},
	}
	for _, tc := range cases {
		lc, err := SliderToLC(spec, tc.slider)
		if err != nil {
			t.Fatalf("SliderToLC(%v) error: %v", tc.slider, err)
		}
		if !almostEqual(lc, tc.wantLC, 1e-9) {
			t.Fatalf("SliderToLC(%v) = %v, want %v", tc.slider, lc, tc.wantLC)
		}
		got, err := LCToSlider(spec, lc)
		if err != nil {
			t.Fatalf("LCToSlider(%v) error: %v", lc, err)
		}
		if !almostEqual(got, tc.slider, 1e-9) {
			t.Fatalf("LCToSlider(%v) = %v, want %v", lc, got, tc.slider)
		}
	}
	clampedLow, err := LCToSlider(spec, 0.0001)
	if err != nil || clampedLow != 0 {
		t.Fatalf("expected clamp to 0, got %v (err %v)", clampedLow, err)
	}
	clampedHigh, err := LCToSlider(spec, 1.0)
	if err != nil || clampedHigh != 100 {
		t.Fatalf("expected clamp to 100, got %v (err %v)", clampedHigh, err)
	}
}

func TestSliderCmPer360AndRoundTrip(t *testing.T) {
	spec := DefaultPUBGSpec()
	// DefaultInput.ini FOVScale=0.011110 -> 0.02 * 2.5 * (90 * 0.011110) = 0.049995 deg/count.
	wantYaw := 0.02 * 2.5 * (90.0 / spec.BaseFOVRef)
	yaw, err := YawDegPerCount(spec, 50, 90)
	if err != nil || !almostEqual(yaw, wantYaw, 1e-9) {
		t.Fatalf("YawDegPerCount = %v (err %v), want %v", yaw, err, wantYaw)
	}
	wantCm := (360.0 * CmPerInch) / (800.0 * wantYaw)
	cm, err := SliderToCmPer360(spec, 50, 800, 90)
	if err != nil || !almostEqual(cm, wantCm, 1e-6) {
		t.Fatalf("SliderToCmPer360 = %v (err %v), want %v", cm, err, wantCm)
	}
	slider, lc, err := CmPer360ToSlider(spec, 35.0, 800, 103)
	if err != nil {
		t.Fatalf("CmPer360ToSlider error: %v", err)
	}
	if !almostEqual(slider, roundTo(slider, 1), 1e-12) {
		t.Fatalf("slider not rounded to 1 decimal: %v", slider)
	}
	if !almostEqual(lc, roundTo(lc, 6), 1e-12) {
		t.Fatalf("lc not rounded to 6 decimals: %v", lc)
	}
	actualCm, err := SliderToCmPer360(spec, slider, 800, 103)
	if err != nil || !almostEqual(actualCm, 35.0, 0.25) {
		t.Fatalf("round-trip cm/360 = %v (err %v), want ~35.0", actualCm, err)
	}
}

func TestMigrateSensitivityPreservesCmPer360(t *testing.T) {
	spec := DefaultPUBGSpec()
	migrated, err := MigrateSensitivity(spec, 50, 800, 1600)
	if err != nil {
		t.Fatalf("MigrateSensitivity error: %v", err)
	}
	for _, fov := range []float64{80, 90, 103} {
		origCm, err := SliderToCmPer360(spec, 50, 800, fov)
		if err != nil {
			t.Fatalf("orig SliderToCmPer360 error: %v", err)
		}
		newCm, err := SliderToCmPer360(spec, migrated, 1600, fov)
		if err != nil {
			t.Fatalf("new SliderToCmPer360 error: %v", err)
		}
		if !almostEqual(origCm, newCm, 1e-6) {
			t.Fatalf("fov %v: orig=%v new=%v", fov, origCm, newCm)
		}
	}
}

func TestVerticalFOVAndAimStyle(t *testing.T) {
	vfov, err := VerticalFOVDeg(103, 16.0/9.0)
	if err != nil || !almostEqual(vfov, 70.5328, 1e-3) {
		t.Fatalf("VerticalFOVDeg = %v (err %v), want ~70.5328", vfov, err)
	}
	if _, err := VerticalFOVDeg(0, 1.77); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for zero hfov, got %v", err)
	}
	if ClassifyAimStyle(24.9) != AimStyleWrist ||
		ClassifyAimStyle(25.0) != AimStyleHybrid ||
		ClassifyAimStyle(45.0) != AimStyleHybrid ||
		ClassifyAimStyle(45.1) != AimStyleArm {
		t.Fatalf("unexpected aim style classifications")
	}
}

func TestBuildProfileStrategies(t *testing.T) {
	spec := DefaultPUBGSpec()
	input := CalibrationInput{
		NominalDPI: 800, MeasuredDPI: 800,
		ScreenWidth: 1920, ScreenHeight: 1080, FOV: 103,
	}
	baseCm := 35.0
	native, err := BuildProfile(spec, input, ProfileOptions{
		BaseCmPer360: baseCm, Strategy: StrategyNativeUniform,
	})
	if err != nil {
		t.Fatalf("native BuildProfile error: %v", err)
	}
	if native.VerticalMultiplier != 1.0 {
		t.Fatalf("expected default vertical multiplier 1.0, got %v", native.VerticalMultiplier)
	}
	if len(native.Slots) != len(AllScopes) {
		t.Fatalf("expected %d slots, got %d", len(AllScopes), len(native.Slots))
	}
	genSlider := native.Slots[ScopeGeneral].Slider
	for _, s := range AllScopes {
		if native.Slots[s].Slider != genSlider {
			t.Fatalf("native uniform slot %s slider %v != general %v", s, native.Slots[s].Slider, genSlider)
		}
	}

	mdv, err := BuildProfile(spec, input, ProfileOptions{
		BaseCmPer360: baseCm, VerticalMultiplier: 2.0, Strategy: StrategyMDV0,
	})
	if err != nil {
		t.Fatalf("mdv0 BuildProfile error: %v", err)
	}
	if mdv.VerticalMultiplier != MaxVerticalMultiplier {
		t.Fatalf("expected clamped vertical multiplier %v, got %v", MaxVerticalMultiplier, mdv.VerticalMultiplier)
	}
	hybrid, err := BuildProfile(spec, input, ProfileOptions{
		BaseCmPer360: baseCm, VerticalMultiplier: 1.1, Strategy: StrategyProHybrid,
	})
	if err != nil {
		t.Fatalf("pro_hybrid BuildProfile error: %v", err)
	}
	expectedBoost := mdv.Slots[Scope4x].CmPer360 / spec.Scopes[Scope4x].ProHybridBoost
	if !almostEqual(hybrid.Slots[Scope4x].CmPer360, expectedBoost, 1e-6) {
		t.Fatalf("pro_hybrid 4x cm=%v, want %v", hybrid.Slots[Scope4x].CmPer360, expectedBoost)
	}
}

func TestMathValidationErrors(t *testing.T) {
	spec := DefaultPUBGSpec()
	if _, err := SliderToLC(spec, -1); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for slider < 0")
	}
	if _, err := SliderToLC(spec, 101); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for slider > 100")
	}
	if _, err := LCToSlider(spec, 0); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for lc <= 0")
	}
	if _, _, err := CmPer360ToSlider(spec, 0, 800, 90); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for cmPer360 <= 0")
	}
	badInput := CalibrationInput{NominalDPI: 800, MeasuredDPI: 800, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 70}
	if _, err := BuildProfile(spec, badInput, ProfileOptions{BaseCmPer360: 35, Strategy: StrategyMDV0}); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for FOV < MinFOVDeg")
	}
}
