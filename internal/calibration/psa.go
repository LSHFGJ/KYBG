package calibration

import (
	"math"
	"sort"
)

const (
	// BaselineSampleCount is the required number of natural comfort glides.
	BaselineSampleCount = 5
	// WristMaxCmPer360 is the upper cm/360 threshold for wrist aiming.
	WristMaxCmPer360 = 25.0
	// HybridMaxCmPer360 is the upper cm/360 threshold for hybrid aiming.
	HybridMaxCmPer360 = 45.0

	psaMinRounds       = 5
	psaMaxRounds       = 6
	psaDeadband        = 0.05
	psaConvergeRelTol  = 0.03
	psaLowerBoundRatio = 0.5
	psaUpperBoundRatio = 1.5
)

// PSAFlickMetrics captures per-round flick target performance statistics.
type PSAFlickMetrics struct {
	OvershootRatio  float64
	UndershootRatio float64
	CorrectionCount int
	SettleMs        float64
}

// PSARoundRecord stores one completed PSA iteration.
type PSARoundRecord struct {
	Round    int
	CmPer360 float64
	Metrics  PSAFlickMetrics
	Score    float64
}

// PSASession manages the 5-6 round Improved PSA binary-search state machine.
type PSASession struct {
	InitialCmPer360 float64
	CurrentCmPer360 float64
	LowCmPer360     float64
	HighCmPer360    float64
	MaxRounds       int
	History         []PSARoundRecord
	Converged       bool
}

// ClassifyAimStyle maps cm/360 to wrist, hybrid, or arm aiming style.
func ClassifyAimStyle(cmPer360 float64) AimStyle {
	if cmPer360 < WristMaxCmPer360 {
		return AimStyleWrist
	}
	if cmPer360 <= HybridMaxCmPer360 {
		return AimStyleHybrid
	}
	return AimStyleArm
}

// ComputeNaturalBaseline calculates the initial candidate cm/360 and aim style
// from 5 natural comfort glide samples using a trimmed mean (dropping min and max).
func ComputeNaturalBaseline(samplesCmPer360 []float64) (float64, AimStyle, error) {
	if len(samplesCmPer360) != BaselineSampleCount {
		return 0, "", ErrInvalidInput
	}
	sorted := make([]float64, len(samplesCmPer360))
	for i, v := range samplesCmPer360 {
		if !isPositiveFinite(v) {
			return 0, "", ErrInvalidInput
		}
		sorted[i] = v
	}
	sort.Float64s(sorted)
	trimmedSum := sorted[1] + sorted[2] + sorted[3]
	baseline := math.Round((trimmedSum/3.0)*100) / 100
	return baseline, ClassifyAimStyle(baseline), nil
}

// NewPSASession initializes an Improved PSA binary-search session.
func NewPSASession(initialCmPer360 float64, maxRounds int) (*PSASession, error) {
	if !isPositiveFinite(initialCmPer360) {
		return nil, ErrInvalidInput
	}
	if maxRounds == 0 {
		maxRounds = psaMaxRounds
	}
	if maxRounds < psaMinRounds || maxRounds > psaMaxRounds {
		return nil, ErrInvalidInput
	}
	return &PSASession{
		InitialCmPer360: initialCmPer360,
		CurrentCmPer360: initialCmPer360,
		LowCmPer360:     initialCmPer360 * psaLowerBoundRatio,
		HighCmPer360:    initialCmPer360 * psaUpperBoundRatio,
		MaxRounds:       maxRounds,
		History:         make([]PSARoundRecord, 0, maxRounds),
	}, nil
}

// Step evaluates one flick round and updates the binary-search cm/360 bracket.
// Overshooting lowers sensitivity (increases cm/360); undershooting raises it.
func (s *PSASession) Step(metrics PSAFlickMetrics) (PSARoundRecord, error) {
	if s == nil || s.Converged || len(s.History) >= s.MaxRounds {
		return PSARoundRecord{}, ErrInvalidInput
	}
	if err := validateFlickMetrics(metrics); err != nil {
		return PSARoundRecord{}, err
	}

	record := PSARoundRecord{
		Round:    len(s.History) + 1,
		CmPer360: math.Round(s.CurrentCmPer360*100) / 100,
		Metrics:  metrics,
		Score:    scorePSARound(metrics),
	}
	s.History = append(s.History, record)
	s.advanceBracket(metrics.OvershootRatio - metrics.UndershootRatio)

	relWidth := (s.HighCmPer360 - s.LowCmPer360) / s.CurrentCmPer360
	if len(s.History) >= s.MaxRounds || relWidth <= psaConvergeRelTol {
		s.Converged = true
	}
	return record, nil
}

// Result returns the current PSA summary after completed rounds.
func (s *PSASession) Result() PSATestResult {
	optimal := math.Round(s.CurrentCmPer360*100) / 100
	return PSATestResult{
		InitialCmPer360: s.InitialCmPer360,
		OptimalCmPer360: optimal,
		AimStyle:        ClassifyAimStyle(optimal),
		RoundsCompleted: len(s.History),
		Converged:       s.Converged,
	}
}

func (s *PSASession) advanceBracket(bias float64) {
	if bias > psaDeadband {
		s.LowCmPer360 = s.CurrentCmPer360
		s.CurrentCmPer360 = (s.LowCmPer360 + s.HighCmPer360) * 0.5
		return
	}
	if bias < -psaDeadband {
		s.HighCmPer360 = s.CurrentCmPer360
		s.CurrentCmPer360 = (s.LowCmPer360 + s.HighCmPer360) * 0.5
		return
	}
	s.LowCmPer360 = (s.LowCmPer360 + s.CurrentCmPer360) * 0.5
	s.HighCmPer360 = (s.HighCmPer360 + s.CurrentCmPer360) * 0.5
}

func validateFlickMetrics(m PSAFlickMetrics) error {
	if math.IsNaN(m.OvershootRatio) || math.IsInf(m.OvershootRatio, 0) || m.OvershootRatio < 0 {
		return ErrInvalidInput
	}
	if math.IsNaN(m.UndershootRatio) || math.IsInf(m.UndershootRatio, 0) || m.UndershootRatio < 0 {
		return ErrInvalidInput
	}
	if m.CorrectionCount < 0 {
		return ErrInvalidInput
	}
	if math.IsNaN(m.SettleMs) || math.IsInf(m.SettleMs, 0) || m.SettleMs < 0 {
		return ErrInvalidInput
	}
	return nil
}

func scorePSARound(m PSAFlickMetrics) float64 {
	errorPenalty := (m.OvershootRatio+m.UndershootRatio)*50.0 +
		float64(m.CorrectionCount)*8.0 +
		(m.SettleMs / 40.0)
	score := clampFloat(100.0-errorPenalty, 0, 100)
	return math.Round(score*100) / 100
}
