package calibration

import (
	"errors"
	"math"
	"testing"
)

type stubDetector struct {
	running bool
	err     error
}

func (s stubDetector) IsProcessRunning(name string) (bool, error) {
	if s.err != nil {
		return false, s.err
	}
	return s.running && name == "TslGame.exe", nil
}

func TestCalibrationInputValidate(t *testing.T) {
	valid := CalibrationInput{NominalDPI: 800, MeasuredDPI: 790, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 90}
	if err := valid.Validate(); err != nil {
		t.Fatalf("expected valid input, got %v", err)
	}
	cases := []CalibrationInput{
		{NominalDPI: 0, MeasuredDPI: 800, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 90},
		{NominalDPI: 800, MeasuredDPI: -1, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 90},
		{NominalDPI: 800, MeasuredDPI: 800, ScreenWidth: 0, ScreenHeight: 1080, FOV: 90},
		{NominalDPI: 800, MeasuredDPI: 800, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 79},
		{NominalDPI: 800, MeasuredDPI: 800, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 104},
	}
	for i, tc := range cases {
		if err := tc.Validate(); !errors.Is(err, ErrInvalidInput) {
			t.Fatalf("case %d: expected ErrInvalidInput, got %v", i, err)
		}
	}
}

func TestCalibrate10cmDPI(t *testing.T) {
	// 10cm = 3.937007874 inches; 3150 counts / 3.937007874 = 800.1 DPI
	res, err := Calibrate10cmDPI(3150, 800)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if math.Abs(res.MeasuredDPI-800.1) > 0.2 {
		t.Fatalf("unexpected measured DPI: %v", res.MeasuredDPI)
	}
	if math.Abs(res.DeviationPct-0.01) > 0.05 {
		t.Fatalf("unexpected deviation pct: %v", res.DeviationPct)
	}
	if _, err := Calibrate10cmDPI(0, 800); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for 0 counts, got %v", err)
	}
	if _, err := Calibrate10cmDPI(50, 1600); !errors.Is(err, ErrAnomalousDPI) {
		t.Fatalf("expected ErrAnomalousDPI for extreme under-count, got %v", err)
	}
}

func TestNaturalBaselineAndAimStyle(t *testing.T) {
	samples := []float64{10.0, 28.0, 30.0, 32.0, 90.0}
	cm, style, err := ComputeNaturalBaseline(samples)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if cm != 30.0 || style != AimStyleHybrid {
		t.Fatalf("got (%v, %s), want (30.0, hybrid)", cm, style)
	}
	if ClassifyAimStyle(20) != AimStyleWrist || ClassifyAimStyle(50) != AimStyleArm {
		t.Fatal("unexpected aim style classification")
	}
	if _, _, err := ComputeNaturalBaseline([]float64{30, 31}); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for wrong sample count, got %v", err)
	}
}

func TestPSAConvergenceDirections(t *testing.T) {
	// Persistent overshoot must lower sensitivity (increase cm/360).
	overSession, err := NewPSASession(30.0, 5)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	for i := 0; i < 5; i++ {
		if _, err := overSession.Step(PSAFlickMetrics{OvershootRatio: 0.35, CorrectionCount: 2, SettleMs: 320}); err != nil {
			t.Fatalf("step %d failed: %v", i, err)
		}
	}
	overRes := overSession.Result()
	if !overRes.Converged || overRes.OptimalCmPer360 <= 30.0 {
		t.Fatalf("overshoot should increase cm/360 and converge, got %+v", overRes)
	}

	// Persistent undershoot must raise sensitivity (decrease cm/360).
	underSession, err := NewPSASession(30.0, 6)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	for i := 0; i < 6; i++ {
		if _, err := underSession.Step(PSAFlickMetrics{UndershootRatio: 0.35, CorrectionCount: 2, SettleMs: 320}); err != nil {
			t.Fatalf("step %d failed: %v", i, err)
		}
	}
	underRes := underSession.Result()
	if !underRes.Converged || underRes.OptimalCmPer360 >= 30.0 {
		t.Fatalf("undershoot should decrease cm/360 and converge, got %+v", underRes)
	}
}

func TestAnalyzeTrackingJitter(t *testing.T) {
	smooth := make([]RawSample, 20)
	jittery := make([]RawSample, 20)
	for i := 0; i < 20; i++ {
		smooth[i] = RawSample{DX: 10, DY: 0, DTUs: 1000}
		dx := int32(25)
		if i%2 == 1 {
			dx = -20
		}
		jittery[i] = RawSample{DX: dx, DY: 0, DTUs: 1000}
	}

	smoothRes, err := AnalyzeTrackingJitter(smooth, 35.0)
	if err != nil {
		t.Fatalf("smooth tracking failed: %v", err)
	}
	if smoothRes.DampingAppliedPct != 0 || smoothRes.AdjustedCmPer360 != 35.0 {
		t.Fatalf("expected zero damping for smooth input, got %+v", smoothRes)
	}

	jitterRes, err := AnalyzeTrackingJitter(jittery, 35.0)
	if err != nil {
		t.Fatalf("jittery tracking failed: %v", err)
	}
	if jitterRes.DampingAppliedPct < 3.0 || jitterRes.DampingAppliedPct > 8.0 {
		t.Fatalf("expected damping in [3, 8]%%, got %+v", jitterRes)
	}
	if jitterRes.AdjustedCmPer360 <= 35.0 {
		t.Fatalf("expected increased cm/360 after damping, got %+v", jitterRes)
	}
}

func TestAnalyzeVerticalPull(t *testing.T) {
	samples := make([]RawSample, 12)
	for i := range samples {
		// 800 counts/sec downward (DY=8 per 10ms) with 10% horizontal crosstalk.
		samples[i] = RawSample{DX: 1, DY: 10, DTUs: 10000}
	}
	// Target 2000 counts/s, actual 1000 counts/s -> ratio 0.5 -> raw mult 2.0 -> clamped 1.50.
	res, err := AnalyzeVerticalPull(samples, 2000.0)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if res.RecommendedVerticalMultiplier != MaxVerticalMultiplier {
		t.Fatalf("expected clamped multiplier %v, got %v", MaxVerticalMultiplier, res.RecommendedVerticalMultiplier)
	}
	if math.Abs(res.HorizontalCrosstalkPct-10.0) > 0.01 {
		t.Fatalf("expected 10%% crosstalk, got %v", res.HorizontalCrosstalkPct)
	}
}

func TestSafetyGuard(t *testing.T) {
	blocked := NewGuard(stubDetector{running: true})
	if err := blocked.EnsureSafe(); !errors.Is(err, ErrGameRunning) {
		t.Fatalf("expected ErrGameRunning, got %v", err)
	}
	ran := false
	err := blocked.RunProtected(func() error { ran = true; return nil })
	if !errors.Is(err, ErrGameRunning) || ran {
		t.Fatalf("expected callback blocked, ran=%v err=%v", ran, err)
	}

	nilGuard := NewGuard(nil)
	if err := nilGuard.EnsureSafe(); !errors.Is(err, ErrNoProcessDetector) {
		t.Fatalf("expected ErrNoProcessDetector, got %v", err)
	}

	errGuard := NewGuard(stubDetector{err: errors.New("probe failed")})
	if err := errGuard.EnsureSafe(); err == nil {
		t.Fatal("expected detector error to fail closed")
	}

	safe := NewGuard(stubDetector{running: false})
	if err := safe.RunProtected(func() error { ran = true; return nil }); err != nil || !ran {
		t.Fatalf("expected safe execution, ran=%v err=%v", ran, err)
	}
}
