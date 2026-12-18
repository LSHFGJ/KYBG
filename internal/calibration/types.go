// Package calibration provides offline, read-only mouse sensitivity calibration
// algorithms and PUBG scope conversion math for KYBG Calibration Lab V1.
package calibration

import (
	"errors"
	"math"
)

const (
	// MinFOVDeg is the minimum supported PUBG horizontal FOV in degrees.
	MinFOVDeg = 80.0
	// MaxFOVDeg is the maximum supported PUBG horizontal FOV in degrees.
	MaxFOVDeg = 103.0

	// MinVerticalMultiplier is the lower clamp for vertical sensitivity.
	MinVerticalMultiplier = 0.70
	// MaxVerticalMultiplier is the upper clamp for vertical sensitivity.
	MaxVerticalMultiplier = 1.50
)

var (
	// ErrInvalidInput indicates out-of-range or non-finite calibration inputs.
	ErrInvalidInput = errors.New("calibration: invalid input")
	// ErrInsufficientData indicates too few samples to compute a metric.
	ErrInsufficientData = errors.New("calibration: insufficient sample data")
)

// MonitorDistanceMode selects the focal-length / monitor-distance matching rule.
type MonitorDistanceMode string

const (
	MonitorDistance0   MonitorDistanceMode = "md0"
	MonitorDistance75  MonitorDistanceMode = "md75"
	MonitorDistance100 MonitorDistanceMode = "md100"
)

// AimStyle classifies a player's physical aiming ergonomics from cm/360.
type AimStyle string

const (
	AimStyleWrist  AimStyle = "wrist"
	AimStyleHybrid AimStyle = "hybrid"
	AimStyleArm    AimStyle = "arm"
)

// ScopeType identifies a PUBG sensitivity slot.
type ScopeType string

const (
	ScopeGeneral    ScopeType = "General"
	ScopeTargeting  ScopeType = "Targeting"
	ScopeIronRedDot ScopeType = "IronRedDot"
	Scope2x         ScopeType = "Scope2x"
	Scope3x         ScopeType = "Scope3x"
	Scope4x         ScopeType = "Scope4x"
	Scope6x         ScopeType = "Scope6x"
	Scope8x         ScopeType = "Scope8x"
	Scope15x        ScopeType = "Scope15x"
)

// CalibrationInput holds the physical display and mouse parameters.
type CalibrationInput struct {
	NominalDPI   float64
	MeasuredDPI  float64
	ScreenWidth  int
	ScreenHeight int
	FOV          float64
}

// Validate checks that physical calibration parameters are finite and in bounds.
func (c CalibrationInput) Validate() error {
	if !isPositiveFinite(c.NominalDPI) || !isPositiveFinite(c.MeasuredDPI) {
		return ErrInvalidInput
	}
	if c.ScreenWidth <= 0 || c.ScreenHeight <= 0 {
		return ErrInvalidInput
	}
	if math.IsNaN(c.FOV) || math.IsInf(c.FOV, 0) || c.FOV < MinFOVDeg || c.FOV > MaxFOVDeg {
		return ErrInvalidInput
	}
	return nil
}

// AspectRatio returns the display width-to-height ratio.
func (c CalibrationInput) AspectRatio() float64 {
	return float64(c.ScreenWidth) / float64(c.ScreenHeight)
}

// RawSample represents a single raw mouse delta sample with elapsed microseconds.
type RawSample struct {
	DX   int32
	DY   int32
	DTUs uint64
}

// DPITestResult summarizes the 10cm physical glide DPI measurement.
type DPITestResult struct {
	NominalDPI   float64
	MeasuredDPI  float64
	DeviationPct float64
	TotalCounts  int64
	DistanceCm   float64
}

// PSATestResult summarizes the Improved PSA convergence outcome.
type PSATestResult struct {
	InitialCmPer360 float64
	OptimalCmPer360 float64
	AimStyle        AimStyle
	RoundsCompleted int
	Converged       bool
}

// TrackingTestResult summarizes smooth tracking jitter and damping output.
type TrackingTestResult struct {
	VelocityDiffVariance  float64
	DirectionReversalRate float64
	DampingAppliedPct     float64
	AdjustedCmPer360      float64
}

// VerticalTestResult summarizes vertical pull-down tracking and crosstalk.
type VerticalTestResult struct {
	AvgVerticalRateRatio          float64
	HorizontalCrosstalkPct        float64
	RecommendedVerticalMultiplier float64
}

// TestSuiteSummary aggregates all four offline calibration test results.
type TestSuiteSummary struct {
	DPI      DPITestResult
	PSA      PSATestResult
	Tracking TrackingTestResult
	Vertical VerticalTestResult
}

// PUBGSensitivityProfile holds the calibrated in-game PUBG sensitivity values.
type PUBGSensitivityProfile struct {
	General            float64
	Targeting          float64
	IronRedDot         float64
	Scope2x            float64
	Scope3x            float64
	Scope4x            float64
	Scope6x            float64
	Scope8x            float64
	Scope15x           float64
	VerticalMultiplier float64
	BaseCmPer360       float64
	AimStyle           AimStyle
}

func isPositiveFinite(v float64) bool {
	return !math.IsNaN(v) && !math.IsInf(v, 0) && v > 0
}

func clampFloat(v, minVal, maxVal float64) float64 {
	if v < minVal {
		return minVal
	}
	if v > maxVal {
		return maxVal
	}
	return v
}
