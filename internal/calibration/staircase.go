package calibration

import "math"

const (
	defaultStaircaseMinCm = 15.0
	defaultStaircaseMaxCm = 75.0
	defaultMaxTrials      = 14
	defaultTargetRev      = 4
	staircaseDeadbandDeg  = 0.35
	initialStepFraction   = 0.18
	stepDecayFactor       = 0.65
	deadbandDecayFactor   = 0.80
	minStepFraction       = 0.03
	wristThresholdCm      = 25.0
	hybridThresholdCm     = 45.0
)

// FlickTrialMetrics captures outcome telemetry for one flick-to-stop trial.
type FlickTrialMetrics struct {
	TargetDistDeg    float64
	TargetWidthDeg   float64
	FirstStopErrDeg  float64
	MicroCorrections int
	SettleMs         float64
	Hit              bool
}

// TrialRecord stores the inputs, derived Fitts metrics, and step decision for a trial.
type TrialRecord struct {
	TrialIndex    int
	CmPer360      float64
	NextCmPer360  float64
	Metrics       FlickTrialMetrics
	FittsID       float64
	ThroughputBPS float64
	OvershootPct  float64
	Direction     int
	Reversal      bool
	StepFraction  float64
}

// StaircaseConfig configures an adaptive 1-up/1-down sensitivity staircase.
type StaircaseConfig struct {
	InitialCmPer360 float64
	MinCmPer360     float64
	MaxCmPer360     float64
	MaxTrials       int
	TargetReversals int
	Role            RolePreference
}

// StaircaseSession tracks state for a reversal-decaying sensitivity bracket finder.
type StaircaseSession struct {
	cfg          StaircaseConfig
	currentCm    float64
	stepFraction float64
	lastDir      int
	reversals    int
	reversalPts  []float64
	trials       []TrialRecord
	done         bool
}

// NewStaircaseSession validates configuration and initializes a staircase session.
func NewStaircaseSession(cfg StaircaseConfig) (*StaircaseSession, error) {
	norm := normalizeStaircaseConfig(cfg)
	if !isPositiveFinite(norm.InitialCmPer360) || !isPositiveFinite(norm.MinCmPer360) {
		return nil, ErrInvalidInput
	}
	if !isPositiveFinite(norm.MaxCmPer360) || norm.MaxCmPer360 <= norm.MinCmPer360 {
		return nil, ErrInvalidInput
	}
	if norm.MaxTrials <= 0 || norm.TargetReversals <= 0 {
		return nil, ErrInvalidInput
	}
	start := clampFloat(norm.InitialCmPer360, norm.MinCmPer360, norm.MaxCmPer360)
	return &StaircaseSession{
		cfg:          norm,
		currentCm:    start,
		stepFraction: initialStepFraction,
	}, nil
}

func normalizeStaircaseConfig(cfg StaircaseConfig) StaircaseConfig {
	if cfg.MinCmPer360 == 0 {
		cfg.MinCmPer360 = defaultStaircaseMinCm
	}
	if cfg.MaxCmPer360 == 0 {
		cfg.MaxCmPer360 = defaultStaircaseMaxCm
	}
	if cfg.MaxTrials == 0 {
		cfg.MaxTrials = defaultMaxTrials
	}
	if cfg.TargetReversals == 0 {
		cfg.TargetReversals = defaultTargetRev
	}
	if cfg.Role == "" {
		cfg.Role = RoleBalanced
	}
	return cfg
}

// CurrentCmPer360 returns the active trial sensitivity in cm/360.
func (s *StaircaseSession) CurrentCmPer360() float64 {
	return s.currentCm
}

// Done reports whether target reversals or max trials have been reached.
func (s *StaircaseSession) Done() bool {
	return s.done
}

// RecordTrial evaluates a completed flick trial and advances the staircase.
func (s *StaircaseSession) RecordTrial(m FlickTrialMetrics) (TrialRecord, error) {
	if err := validateFlickMetrics(m); err != nil {
		return TrialRecord{}, err
	}
	fittsID := math.Log2(m.TargetDistDeg/m.TargetWidthDeg + 1.0)
	bps := fittsID / (m.SettleMs / 1000.0)
	dir := classifyStopDirection(m.FirstStopErrDeg)
	reversal := s.updateDirectionAndStep(dir)
	prevCm := s.currentCm
	nextCm := s.applyStep(dir)
	s.currentCm = nextCm

	rec := TrialRecord{
		TrialIndex:    len(s.trials),
		CmPer360:      roundTo(prevCm, 2),
		NextCmPer360:  roundTo(nextCm, 2),
		Metrics:       m,
		FittsID:       roundTo(fittsID, 3),
		ThroughputBPS: roundTo(bps, 3),
		OvershootPct:  roundTo(m.FirstStopErrDeg/m.TargetDistDeg*100.0, 2),
		Direction:     dir,
		Reversal:      reversal,
		StepFraction:  roundTo(s.stepFraction, 4),
	}
	s.trials = append(s.trials, rec)
	s.done = s.reversals >= s.cfg.TargetReversals || len(s.trials) >= s.cfg.MaxTrials
	return rec, nil
}

func validateFlickMetrics(m FlickTrialMetrics) error {
	if !isPositiveFinite(m.TargetDistDeg) || !isPositiveFinite(m.TargetWidthDeg) {
		return ErrInvalidInput
	}
	if !isPositiveFinite(m.SettleMs) || !isFinite(m.FirstStopErrDeg) {
		return ErrInvalidInput
	}
	return nil
}

func classifyStopDirection(errDeg float64) int {
	if errDeg > staircaseDeadbandDeg {
		return 1
	}
	if errDeg < -staircaseDeadbandDeg {
		return -1
	}
	return 0
}

func (s *StaircaseSession) updateDirectionAndStep(dir int) bool {
	if dir == 0 {
		s.stepFraction = math.Max(minStepFraction, s.stepFraction*deadbandDecayFactor)
		return false
	}
	reversal := s.lastDir != 0 && dir != s.lastDir
	if reversal {
		s.reversals++
		s.reversalPts = append(s.reversalPts, s.currentCm)
		s.stepFraction = math.Max(minStepFraction, s.stepFraction*stepDecayFactor)
	}
	s.lastDir = dir
	return reversal
}

func (s *StaircaseSession) applyStep(dir int) float64 {
	if dir == 0 {
		return s.currentCm
	}
	scale := 1.0 + float64(dir)*s.stepFraction
	return clampFloat(s.currentCm*scale, s.cfg.MinCmPer360, s.cfg.MaxCmPer360)
}

// Bracket summarizes the converged comfort cm/360 range and role-biased recommendation.
func (s *StaircaseSession) Bracket() ComfortBracket {
	low, high := s.bracketBounds()
	recCm := low + (high-low)*roleBias(s.cfg.Role)
	avgBPS, avgOver, avgSettle := s.averageMetrics()
	return ComfortBracket{
		LowCmPer360:         roundTo(low, 2),
		HighCmPer360:        roundTo(high, 2),
		RecommendedCmPer360: roundTo(recCm, 2),
		AimStyle:            classifyAimStyle(recCm),
		Role:                s.cfg.Role,
		Confidence:          roundTo(s.computeConfidence(low, high), 3),
		Reversals:           s.reversals,
		TrialsCompleted:     len(s.trials),
		AvgThroughputBPS:    roundTo(avgBPS, 3),
		AvgOvershootPct:     roundTo(avgOver, 2),
		AvgSettleMs:         roundTo(avgSettle, 1),
	}
}

func (s *StaircaseSession) bracketBounds() (float64, float64) {
	if len(s.reversalPts) >= 2 {
		return minMaxTail(s.reversalPts, 4)
	}
	if len(s.trials) == 0 {
		return s.currentCm, s.currentCm
	}
	recent := make([]float64, len(s.trials))
	for i, t := range s.trials {
		recent[i] = t.CmPer360
	}
	return minMaxTail(recent, 4)
}

func minMaxTail(vals []float64, limit int) (float64, float64) {
	start := 0
	if len(vals) > limit {
		start = len(vals) - limit
	}
	low, high := vals[start], vals[start]
	for _, v := range vals[start+1:] {
		if v < low {
			low = v
		}
		if v > high {
			high = v
		}
	}
	return low, high
}

func (s *StaircaseSession) computeConfidence(low, high float64) float64 {
	targetRev := math.Max(1.0, float64(s.cfg.TargetReversals))
	trialFactor := math.Min(1.0, float64(len(s.trials))/targetRev)
	if s.reversals == 0 {
		return clampFloat(0.20*trialFactor, 0, 0.25)
	}
	revScore := math.Min(1.0, float64(s.reversals)/targetRev)
	spread := (high - low) / math.Max(low, 1.0)
	tight := clampFloat(1.0-spread/0.50, 0, 1)
	return clampFloat(0.25*trialFactor+0.55*revScore+0.20*revScore*tight, 0, 1)
}

func (s *StaircaseSession) averageMetrics() (float64, float64, float64) {
	if len(s.trials) == 0 {
		return 0, 0, 0
	}
	var sumBPS, sumOver, sumSettle float64
	for _, t := range s.trials {
		sumBPS += t.ThroughputBPS
		sumOver += math.Abs(t.OvershootPct)
		sumSettle += t.Metrics.SettleMs
	}
	n := float64(len(s.trials))
	return sumBPS / n, sumOver / n, sumSettle / n
}

func roleBias(role RolePreference) float64 {
	switch role {
	case RoleEntry:
		return 0.30
	case RoleSniper:
		return 0.72
	default:
		return 0.50
	}
}

func classifyAimStyle(cm float64) AimStyle {
	if cm < wristThresholdCm {
		return AimStyleWrist
	}
	if cm <= hybridThresholdCm {
		return AimStyleHybrid
	}
	return AimStyleArm
}
