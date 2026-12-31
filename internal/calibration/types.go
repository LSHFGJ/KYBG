// Package calibration provides offline, zero-anti-cheat-risk PUBG sensitivity
// auditing, exact engine conversion, statistical calibration, and 3D range
// simulation for KYBG Calibration Lab.
package calibration

import (
	"errors"
	"math"
)

const (
	// MinFOVDeg is the minimum supported PUBG FPP horizontal FOV in degrees.
	MinFOVDeg = 80.0
	// MaxFOVDeg is the maximum supported PUBG FPP horizontal FOV in degrees.
	MaxFOVDeg = 103.0

	// MinVerticalMultiplier is the lower clamp for vertical sensitivity.
	MinVerticalMultiplier = 0.70
	// MaxVerticalMultiplier is the upper clamp for vertical sensitivity.
	MaxVerticalMultiplier = 1.50
)

var (
	// ErrInvalidInput indicates out-of-range or non-finite calibration inputs.
	ErrInvalidInput = errors.New("calibration: invalid input")
	// ErrInsufficientData indicates too few samples to compute a reliable metric.
	ErrInsufficientData = errors.New("calibration: insufficient sample data")
	// ErrAnomalousDPI indicates a physically implausible DPI measurement.
	ErrAnomalousDPI = errors.New("calibration: anomalous DPI measurement")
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

// AllScopes lists PUBG sensitivity slots in standard UI order.
var AllScopes = []ScopeType{
	ScopeGeneral,
	ScopeTargeting,
	ScopeIronRedDot,
	Scope2x,
	Scope3x,
	Scope4x,
	Scope6x,
	Scope8x,
	Scope15x,
}

// ScopeStrategy selects how zoomed scope sensitivities scale from hipfire.
type ScopeStrategy string

const (
	// StrategyMDV0 matches focal-length sensitivity at the crosshair center (0% MDV).
	StrategyMDV0 ScopeStrategy = "mdv0"
	// StrategyProHybrid applies PUBG rifler spray comfort boost on 3x-6x and MDV0 stability on 8x-15x.
	StrategyProHybrid ScopeStrategy = "pro_hybrid"
	// StrategyNativeUniform keeps identical PUBG slider values (linear HFOV scaling).
	StrategyNativeUniform ScopeStrategy = "native_uniform"
)

// RolePreference biases the recommended point inside the comfort cm/360 bracket.
type RolePreference string

const (
	RoleEntry    RolePreference = "entry"
	RoleBalanced RolePreference = "balanced"
	RoleSniper   RolePreference = "sniper"
)

// AimStyle classifies a player's physical aiming ergonomics from cm/360.
type AimStyle string

const (
	AimStyleWrist  AimStyle = "wrist"
	AimStyleHybrid AimStyle = "hybrid"
	AimStyleArm    AimStyle = "arm"
)

// CalibrationInput holds physical display, DPI, and camera parameters.
type CalibrationInput struct {
	NominalDPI   float64
	MeasuredDPI  float64
	ScreenWidth  int
	ScreenHeight int
	FOV          float64
}

// Validate checks that physical parameters are finite and within PUBG limits.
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

// EffectiveDPI returns MeasuredDPI when set, otherwise NominalDPI.
func (c CalibrationInput) EffectiveDPI() float64 {
	if isPositiveFinite(c.MeasuredDPI) {
		return c.MeasuredDPI
	}
	return c.NominalDPI
}

// AspectRatio returns display width divided by height.
func (c CalibrationInput) AspectRatio() float64 {
	return float64(c.ScreenWidth) / float64(c.ScreenHeight)
}

// RawSample captures one foreground raw mouse delta with elapsed microseconds.
type RawSample struct {
	DX         int32
	DY         int32
	DTUs       uint64
	LeftDown   bool
	RightDown  bool
	WheelDelta int16
}

// ScopeSlotValue holds both the PUBG 0-100 slider and exact LastConverted value.
type ScopeSlotValue struct {
	Scope         ScopeType
	Slider        float64
	LastConverted float64
	HFOVDeg       float64
	CmPer360      float64
}

// PUBGSensitivityProfile holds calibrated PUBG sensitivity outputs for all slots.
type PUBGSensitivityProfile struct {
	Strategy           ScopeStrategy
	FPPFOV             float64
	EffectiveDPI       float64
	BaseCmPer360       float64
	VerticalMultiplier float64
	AimStyle           AimStyle
	Slots              map[ScopeType]ScopeSlotValue
}

// DPITestResult summarizes the physical ruler DPI verification.
type DPITestResult struct {
	NominalDPI   float64
	MeasuredDPI  float64
	DeviationPct float64
	TotalCounts  int64
	DistanceCm   float64
}

// ComfortBracket represents a scientifically valid cm/360 operating range.
type ComfortBracket struct {
	LowCmPer360         float64
	HighCmPer360        float64
	RecommendedCmPer360 float64
	AimStyle            AimStyle
	Role                RolePreference
	Confidence          float64
	Reversals           int
	TrialsCompleted     int
	AvgThroughputBPS    float64
	AvgOvershootPct     float64
	AvgSettleMs         float64
}

// TrackingAnalysis summarizes polling-rate-invariant tracking telemetry.
type TrackingAnalysis struct {
	TimeOnTargetPct     float64
	MeanAngularErrorDeg float64
	LagBiasDeg          float64
	JitterEnergy        float64
	EffectiveBinHz      float64
	SuggestedScaleDelta float64
}

// RecoilTierResult captures one vertical-multiplier tier in recoil burst testing.
type RecoilTierResult struct {
	Multiplier          float64
	WeaponID            string
	Scope               ScopeType
	VerticalRMSEDeg     float64
	HorizontalDriftDeg  float64
	TotalPullDistanceCm float64
	Score               float64
}

// RecoilComparison ranks tested vertical multiplier tiers (e.g. 1.00 / 1.10 / 1.20).
type RecoilComparison struct {
	WeaponID              string
	Scope                 ScopeType
	Tiers                 []RecoilTierResult
	RecommendedMultiplier float64
	Summary               string
}

// AuditSeverity categorizes a config or OS audit finding.
type AuditSeverity string

const (
	AuditOK      AuditSeverity = "ok"
	AuditWarning AuditSeverity = "warning"
	AuditError   AuditSeverity = "error"
)

// AuditFinding reports one actionable PUBG or OS mouse-input audit item.
type AuditFinding struct {
	Code     string
	Title    string
	Severity AuditSeverity
	Current  string
	Target   string
	Detail   string
}

// SystemMouseAudit holds read-only Windows mouse settings checked offline.
type SystemMouseAudit struct {
	Supported               bool
	EnhancePointerPrecision bool
	PointerSpeed            int
	DefaultINIPath          string
	INIExists               bool
}

func isPositiveFinite(v float64) bool {
	return !math.IsNaN(v) && !math.IsInf(v, 0) && v > 0
}

func isFinite(v float64) bool {
	return !math.IsNaN(v) && !math.IsInf(v, 0)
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

func roundTo(v float64, decimals int) float64 {
	pow := math.Pow(10, float64(decimals))
	return math.Round(v*pow) / pow
}
