package calibration

import (
	"errors"
	"math"
	"strings"
	"testing"
)

func TestDPIMeasure(t *testing.T) {
	res, err := MeasureEffectiveDPI(3150, 10.0, 800.0)
	if err != nil || math.Abs(res.MeasuredDPI-800.1) > 0.2 {
		t.Fatalf("MeasureEffectiveDPI unexpected: %v %+v", err, res)
	}
	c10, err := Calibrate10cmDPI(3150, 800.0)
	if err != nil || c10.MeasuredDPI != res.MeasuredDPI {
		t.Fatalf("Calibrate10cmDPI mismatch: %v %+v", err, c10)
	}
	if _, err := MeasureEffectiveDPI(0, 10.0, 800.0); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for zero counts, got %v", err)
	}
	if _, err := MeasureEffectiveDPI(50, 10.0, 800.0); !errors.Is(err, ErrAnomalousDPI) {
		t.Fatalf("expected ErrAnomalousDPI for tiny DPI, got %v", err)
	}
	if _, err := MeasureEffectiveDPI(500000, 10.0, 800.0); !errors.Is(err, ErrAnomalousDPI) {
		t.Fatalf("expected ErrAnomalousDPI for huge DPI, got %v", err)
	}
}

func TestDPIRulerSession(t *testing.T) {
	var s DPIRulerSession
	s.AddSample(RawSample{DX: 999})
	if s.TotalCounts() != 0 {
		t.Fatalf("inactive session must ignore samples")
	}
	s.Start(800.0, 10.0)
	s.AddSample(RawSample{DX: -2000})
	s.AddSample(RawSample{DX: -1200})
	s.AddSample(RawSample{DX: 50})
	if s.TotalCounts() != 3150 {
		t.Fatalf("expected 3150 net counts, got %d", s.TotalCounts())
	}
	fin, err := s.Finish()
	if err != nil || math.Abs(fin.MeasuredDPI-800.1) > 0.2 {
		t.Fatalf("session finish failed: %v %+v", err, fin)
	}
	s.Reset()
	if s.TotalCounts() != 0 {
		t.Fatalf("reset must clear counts")
	}
}

func runStaircaseErrs(t *testing.T, s *StaircaseSession, errs []float64) []float64 {
	t.Helper()
	var revSteps []float64
	for _, e := range errs {
		if s.Done() {
			break
		}
		rec, err := s.RecordTrial(FlickTrialMetrics{
			TargetDistDeg: 15, TargetWidthDeg: 2, FirstStopErrDeg: e, SettleMs: 300, Hit: math.Abs(e) < 1.5,
		})
		if err != nil {
			t.Fatalf("record trial failed: %v", err)
		}
		if rec.Reversal {
			revSteps = append(revSteps, rec.StepFraction)
		}
	}
	return revSteps
}

func TestStaircaseReversalsAndBracket(t *testing.T) {
	if _, err := NewStaircaseSession(StaircaseConfig{InitialCmPer360: -1}); !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("expected ErrInvalidInput for negative initial cm")
	}
	s, err := NewStaircaseSession(StaircaseConfig{InitialCmPer360: 35.0, Role: RoleEntry})
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	revSteps := runStaircaseErrs(t, s, []float64{2.0, -1.8, 1.5, -1.2, 0.9, -0.8})
	if !s.Done() || len(revSteps) != 4 {
		t.Fatalf("expected done with 4 reversals, done=%v revs=%d", s.Done(), len(revSteps))
	}
	if revSteps[1] >= revSteps[0] || revSteps[2] >= revSteps[1] {
		t.Fatalf("step fraction did not decay on reversal: %v", revSteps)
	}
	assertValidHybridBracket(t, s.Bracket())
}

func assertValidHybridBracket(t *testing.T, b ComfortBracket) {
	t.Helper()
	if b.LowCmPer360 > b.RecommendedCmPer360 || b.RecommendedCmPer360 > b.HighCmPer360 {
		t.Fatalf("invalid bracket ordering: %+v", b)
	}
	if b.Confidence < 0.7 || b.AimStyle != AimStyleHybrid {
		t.Fatalf("unexpected bracket confidence/style: %+v", b)
	}
}

func TestStaircaseDeadbandAndRecovery(t *testing.T) {
	s, _ := NewStaircaseSession(StaircaseConfig{InitialCmPer360: 22.0, Role: RoleBalanced})
	rec, err := s.RecordTrial(FlickTrialMetrics{TargetDistDeg: 12, TargetWidthDeg: 2, FirstStopErrDeg: 0.2, SettleMs: 250, Hit: true})
	if err != nil || rec.Direction != 0 || rec.NextCmPer360 != rec.CmPer360 {
		t.Fatalf("deadband should hold cm steady: %v %+v", err, rec)
	}
	if rec.FittsID <= 2.5 || rec.ThroughputBPS <= 10.0 {
		t.Fatalf("unexpected Fitts metrics: %+v", rec)
	}
	runStaircaseErrs(t, s, []float64{2.0, 2.0, 2.0})
	if s.CurrentCmPer360() <= 22.0 {
		t.Fatalf("overshoot trials must slow down, got %v", s.CurrentCmPer360())
	}
	runStaircaseErrs(t, s, []float64{-2.0, -2.0, -2.0, -2.0})
	if s.CurrentCmPer360() >= 30.0 {
		t.Fatalf("staircase must recover from early overshoots, got %v", s.CurrentCmPer360())
	}
}

func TestStaircaseStylesAndRoles(t *testing.T) {
	if classifyAimStyle(20) != AimStyleWrist || classifyAimStyle(35) != AimStyleHybrid || classifyAimStyle(55) != AimStyleArm {
		t.Fatalf("aim style thresholds wrong")
	}
	if roleBias(RoleEntry) >= roleBias(RoleBalanced) || roleBias(RoleBalanced) >= roleBias(RoleSniper) {
		t.Fatalf("role bias ordering invalid")
	}
}

func makeSyntheticTracking(dtUs uint64, lagDeg, jitterAmp float64) []TrackingFrame {
	durationUs := uint64(500000)
	frames := make([]TrackingFrame, 0, durationUs/dtUs+1)
	for t, i := uint64(0), 0; t <= durationUs; t, i = t+dtUs, i+1 {
		sec := float64(t) / 1e6
		ty := 10.0 * math.Sin(2.0*math.Pi*sec)
		ay := ty - lagDeg
		if jitterAmp > 0 && i%2 == 1 {
			ay += jitterAmp
		}
		frames = append(frames, TrackingFrame{
			TargetYawDeg: ty, TargetPitchDeg: 0, AimYawDeg: ay, AimPitchDeg: 0,
			TargetRadiusDeg: 2.0, DTUs: dtUs,
		})
	}
	return frames
}

func TestTrackingPollingInvariance(t *testing.T) {
	a125, err1 := AnalyzeTracking(makeSyntheticTracking(8000, 0.8, 0))
	a1000, err2 := AnalyzeTracking(makeSyntheticTracking(1000, 0.8, 0))
	a4000, err3 := AnalyzeTracking(makeSyntheticTracking(250, 0.8, 0))
	if err1 != nil || err2 != nil || err3 != nil {
		t.Fatalf("tracking failed: %v %v %v", err1, err2, err3)
	}
	if math.Abs(a125.MeanAngularErrorDeg-a1000.MeanAngularErrorDeg) > 0.05 ||
		math.Abs(a1000.MeanAngularErrorDeg-a4000.MeanAngularErrorDeg) > 0.01 {
		t.Fatalf("error not polling-rate invariant: 125=%+v 1000=%+v 4000=%+v", a125, a1000, a4000)
	}
	if a1000.EffectiveBinHz != 100.0 || a1000.SuggestedScaleDelta < -0.08 || a1000.SuggestedScaleDelta > 0.08 {
		t.Fatalf("unexpected tracking meta: %+v", a1000)
	}
}

func TestTrackingJitterAndErrors(t *testing.T) {
	smooth, _ := AnalyzeTracking(makeSyntheticTracking(1000, 0.0, 0))
	noisy, _ := AnalyzeTracking(makeSyntheticTracking(2000, 0.0, 0.4))
	if noisy.JitterEnergy <= smooth.JitterEnergy {
		t.Fatalf("expected noisy jitter > smooth jitter: noisy=%v smooth=%v", noisy.JitterEnergy, smooth.JitterEnergy)
	}
	if _, err := AnalyzeTracking([]TrackingFrame{{DTUs: 1000}}); !errors.Is(err, ErrInsufficientData) {
		t.Fatalf("expected ErrInsufficientData, got %v", err)
	}
}

func TestRecoilPattern(t *testing.T) {
	spec := DefaultPUBGSpec().Weapons["beryl"]
	p1 := GenerateBurstPattern(spec, false, 123)
	p2 := GenerateBurstPattern(spec, false, 123)
	pc := GenerateBurstPattern(spec, true, 123)
	if len(p1) != spec.DefaultBurstRounds || p1[5] != p2[5] {
		t.Fatalf("burst pattern must be deterministic with DefaultBurstRounds")
	}
	if p1[1].PitchKickDeg <= p1[0].PitchKickDeg || p1[10].PitchKickDeg <= p1[1].PitchKickDeg || pc[0].PitchKickDeg >= p1[0].PitchKickDeg {
		t.Fatalf("PUBG recoil curve ramp/crouch invalid: stand0=%v stand1=%v stand10=%v crouch0=%v", p1[0].PitchKickDeg, p1[1].PitchKickDeg, p1[10].PitchKickDeg, pc[0].PitchKickDeg)
	}
	maxYaw := spec.HorizontalMaxDeg * spec.AttachmentHorizMult
	for _, st := range p1 {
		if math.Abs(st.YawKickDeg) > maxYaw+1e-9 {
			t.Fatalf("yaw kick out of bounds: %v > %v", st.YawKickDeg, maxYaw)
		}
	}
}

func TestRecoilEvaluation(t *testing.T) {
	comp, err := EvaluateRecoilTiers([]RecoilTrialInput{
		{WeaponID: "beryl", Scope: ScopeIronRedDot, Multiplier: 1.0, EffectiveDPI: 800, VerticalSamplesDeg: []float64{1.2, 1.0}, HorizontalSamplesDeg: []float64{0.2, 0.3}, TotalPullCm: 16.0},
		{WeaponID: "beryl", Scope: ScopeIronRedDot, Multiplier: 1.1, EffectiveDPI: 800, VerticalSamplesDeg: []float64{0.3, 0.2}, HorizontalSamplesDeg: []float64{0.1, 0.1}, TotalPullCm: 11.5},
		{WeaponID: "beryl", Scope: ScopeIronRedDot, Multiplier: 1.2, EffectiveDPI: 800, VerticalSamplesDeg: []float64{0.5, 0.6}, HorizontalSamplesDeg: []float64{0.4, 0.3}, TotalPullCm: 10.0},
	})
	if err != nil || comp.RecommendedMultiplier != 1.1 || !strings.Contains(comp.Summary, "1.10x") {
		t.Fatalf("unexpected recoil recommendation: %v %+v", err, comp)
	}
	if _, err := EvaluateRecoilTiers(nil); !errors.Is(err, ErrInsufficientData) {
		t.Fatalf("expected ErrInsufficientData for empty trials, got %v", err)
	}
}
