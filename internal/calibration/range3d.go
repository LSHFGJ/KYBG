package calibration

import "math"

const (
	rangeDegToRad, rangeRadToDeg = math.Pi / 180.0, 180.0 / math.Pi
	eyeHeightM, minProjDepthM    = 1.65, 0.10
	maxPitchDeg, recoilRecoverHz = 85.0, 10.0
)

// DrillKind selects the active calibration drill inside the 3D aiming range.
type DrillKind string

const (
	DrillFreePractice   DrillKind = "free_practice"
	DrillDPIRuler       DrillKind = "dpi_ruler"
	DrillFlickStaircase DrillKind = "flick_staircase"
	DrillTrackingStrafe DrillKind = "tracking_strafe"
	DrillRecoilBurst    DrillKind = "recoil_burst"
)

// RangeConfig configures the pure-Go 3D first-person aiming range.
type RangeConfig struct {
	Spec                                  PUBGSpec
	PlayerFOV, EffectiveDPI, BaseCmPer360 float64
	VerticalMultiplier                    float64
	Scope                                 ScopeType
	Strategy                              ScopeStrategy
	WeaponID, TrackingTargetSpeed         string
	Drill                                 DrillKind
	Role                                  RolePreference
}

type rangeTarget struct {
	id                                  int
	x, z, vx, health, hitFlash, fromYaw float64
}

// Range3D is a pure-Go 3D first-person aiming range simulation engine.
type Range3D struct {
	cfg                                               RangeConfig
	yawDeg, pitchDeg, activeHFOV, activeCmPer360      float64
	kickYaw, kickPitch, lastOvershoot, trialElapsedMs float64
	recoilTimerMs, recoilPullCm                       float64
	hitCount, trialCount, recoilIdx, recoilTierIdx    int
	prevLeftDown                                      bool
	targets                                           []rangeTarget
	dpiSession                                        DPIRulerSession
	staircase                                         *StaircaseSession
	trackFrames                                       []TrackingFrame
	recoilPattern                                     []RecoilStep
	recoilVertErr, recoilHorizErr                     []float64
	recoilTrials                                      []RecoilTrialInput
	lastBracket                                       *ComfortBracket
	lastTracking                                      *TrackingAnalysis
	lastRecoil                                        *RecoilComparison
	lastDPI                                           *DPITestResult
	statusText                                        string
}

// NewRange3D validates config and creates an initialized 3D aiming range.
func NewRange3D(cfg RangeConfig) (*Range3D, error) {
	fillRangeDefaults(&cfg)
	if !isPositiveFinite(cfg.EffectiveDPI) || !isPositiveFinite(cfg.BaseCmPer360) {
		return nil, ErrInvalidInput
	}
	r := &Range3D{cfg: cfg}
	r.cfg.VerticalMultiplier = clampFloat(cfg.VerticalMultiplier, MinVerticalMultiplier, MaxVerticalMultiplier)
	if err := r.recomputeOptic(); err != nil {
		return nil, err
	}
	return r, r.SetDrill(cfg.Drill)
}

func fillRangeDefaults(cfg *RangeConfig) {
	if len(cfg.Spec.Scopes) == 0 {
		cfg.Spec = DefaultPUBGSpec()
	}
	if cfg.PlayerFOV == 0 {
		cfg.PlayerFOV = 95.0
	}
	if cfg.Scope == "" {
		cfg.Scope = ScopeGeneral
	}
	if cfg.Strategy == "" {
		cfg.Strategy = StrategyProHybrid
	}
	if cfg.Drill == "" {
		cfg.Drill = DrillFreePractice
	}
	if cfg.Role == "" {
		cfg.Role = RoleBalanced
	}
	if cfg.VerticalMultiplier == 0 {
		cfg.VerticalMultiplier = 1.0
	}
	if _, ok := cfg.Spec.Weapons[cfg.WeaponID]; !ok {
		cfg.WeaponID = "beryl"
	}
}

// SetScope switches the active optic and updates HFOV and effective cm/360.
func (r *Range3D) SetScope(scope ScopeType) error {
	if _, err := r.cfg.Spec.EffectiveHFOVDeg(r.cfg.PlayerFOV, scope); err != nil {
		return err
	}
	r.cfg.Scope = scope
	return r.recomputeOptic()
}

// SetStrategy switches the scope scaling strategy and recomputes active optic cm/360.
func (r *Range3D) SetStrategy(strategy ScopeStrategy) error {
	switch strategy {
	case StrategyMDV0, StrategyProHybrid, StrategyNativeUniform:
		r.cfg.Strategy = strategy
		return r.recomputeOptic()
	default:
		return ErrInvalidInput
	}
}

// SetPlayerFOV updates FPP camera FOV and recomputes optic scaling.
func (r *Range3D) SetPlayerFOV(fov float64) error {
	if !isPositiveFinite(fov) || fov < MinFOVDeg || fov > MaxFOVDeg {
		return ErrInvalidInput
	}
	r.cfg.PlayerFOV = fov
	return r.recomputeOptic()
}

// SetEffectiveDPI updates the physical mouse DPI used for count-to-angle conversion.
func (r *Range3D) SetEffectiveDPI(dpi float64) {
	if isPositiveFinite(dpi) {
		r.cfg.EffectiveDPI = dpi
	}
}

// SetTrackingTargetSpeed switches tracking targets between sprint and vehicle speed.
func (r *Range3D) SetTrackingTargetSpeed(mode string) {
	r.cfg.TrackingTargetSpeed = mode
	if r.cfg.Drill == DrillTrackingStrafe && len(r.targets) > 0 {
		sign := 1.0
		if r.targets[0].vx < 0 {
			sign = -1.0
		}
		r.targets[0].vx = sign * r.trackingSpeed()
	}
}

// SetWeapon switches the active weapon used for recoil burst simulation.
func (r *Range3D) SetWeapon(weaponID string) error {
	w, ok := r.cfg.Spec.Weapons[weaponID]
	if !ok {
		return ErrInvalidInput
	}
	r.cfg.WeaponID, r.recoilPattern, r.recoilIdx = weaponID, GenerateBurstPattern(w, true, 42), 0
	return nil
}

// SetDrill switches the active drill mode and resets drill-local state.
func (r *Range3D) SetDrill(drill DrillKind) error {
	r.cfg.Drill, r.prevLeftDown = drill, false
	r.yawDeg, r.pitchDeg, r.kickYaw, r.kickPitch = 0, 0, 0, 0
	r.trialElapsedMs, r.recoilTimerMs, r.recoilPullCm = 0, 0, 0
	r.recoilIdx, r.recoilVertErr, r.recoilHorizErr = 0, nil, nil
	switch drill {
	case DrillDPIRuler:
		r.dpiSession.Start(r.cfg.EffectiveDPI, 10.0)
		r.targets, r.statusText = []rangeTarget{{id: 1, z: 30, health: 100}}, "Glide mouse 10 cm horizontally, then finish"
	case DrillFlickStaircase:
		r.staircase, _ = NewStaircaseSession(StaircaseConfig{InitialCmPer360: r.cfg.BaseCmPer360, Role: r.cfg.Role})
		r.targets, r.statusText = []rangeTarget{{id: 1, x: 4.5, z: 30, health: 100, fromYaw: 0}}, "Flick to target and fire"
	case DrillTrackingStrafe:
		r.trackFrames, r.targets, r.statusText = nil, []rangeTarget{{id: 1, z: 50, vx: r.trackingSpeed(), health: 100}}, "Keep crosshair centered on moving target"
	case DrillRecoilBurst:
		r.recoilTierIdx, r.recoilTrials = 0, nil
		r.recoilPattern = GenerateBurstPattern(r.cfg.Spec.Weapons[r.cfg.WeaponID], true, 42)
		if len(r.cfg.Spec.VerticalTiers) > 0 {
			r.SetVerticalMultiplier(r.cfg.Spec.VerticalTiers[0])
		}
		r.targets, r.statusText = []rangeTarget{{id: 1, z: 30, health: 100}}, "Hold LMB to spray and pull down (Tier 1/3: 1.00x)"
	case DrillFreePractice:
		r.targets, r.statusText = []rangeTarget{{id: 1, x: -6, z: 15, health: 100}, {id: 2, z: 30, health: 100}, {id: 3, x: 8, z: 50, health: 100}}, "Free practice - switch scopes and strategies live"
	default:
		return ErrInvalidInput
	}
	return nil
}

// FinishDPIRuler finalizes the 10cm DPI ruler swipe and updates effective DPI.
func (r *Range3D) FinishDPIRuler() (DPITestResult, error) {
	res, err := r.dpiSession.Finish()
	if err != nil {
		return DPITestResult{}, err
	}
	r.lastDPI = &res
	r.cfg.EffectiveDPI = res.MeasuredDPI
	r.statusText = "10cm DPI calibration updated"
	return res, nil
}

// SetVerticalMultiplier updates the vertical sensitivity multiplier clamped to PUBG bounds.
func (r *Range3D) SetVerticalMultiplier(mult float64) {
	if isPositiveFinite(mult) {
		r.cfg.VerticalMultiplier = clampFloat(mult, MinVerticalMultiplier, MaxVerticalMultiplier)
	}
}

// SetBaseCmPer360 updates hipfire cm/360 and recomputes active optic scaling.
func (r *Range3D) SetBaseCmPer360(cm float64) {
	if isPositiveFinite(cm) {
		r.cfg.BaseCmPer360 = cm
		_ = r.recomputeOptic()
	}
}

func (r *Range3D) trackingSpeed() float64 {
	if r.cfg.TrackingTargetSpeed == "vehicle" {
		return r.cfg.Spec.Movement.VehicleSpeedMPS
	}
	return r.cfg.Spec.Movement.SprintSpeedMPS
}

func (r *Range3D) recomputeOptic() error {
	hfov, err := r.cfg.Spec.EffectiveHFOVDeg(r.cfg.PlayerFOV, r.cfg.Scope)
	if err != nil {
		return err
	}
	r.activeHFOV = hfov
	if r.cfg.Scope == ScopeGeneral {
		r.activeCmPer360 = r.cfg.BaseCmPer360
		return nil
	}
	if r.cfg.Strategy == StrategyNativeUniform {
		r.activeCmPer360 = r.cfg.BaseCmPer360 * (r.cfg.PlayerFOV / hfov)
		return nil
	}
	targetCm := mdv0TargetCm(r.cfg.BaseCmPer360, r.cfg.PlayerFOV, hfov)
	if r.cfg.Strategy == StrategyProHybrid {
		if boost := r.cfg.Spec.Scopes[r.cfg.Scope].ProHybridBoost; isPositiveFinite(boost) {
			targetCm /= boost
		}
	}
	r.activeCmPer360 = targetCm
	return nil
}

// ApplyRawSample feeds one raw mouse sample into camera rotation and active drill logic.
func (r *Range3D) ApplyRawSample(s RawSample) bool {
	if r.cfg.Drill == DrillDPIRuler {
		r.dpiSession.AddSample(s)
	}
	dpc := 360.0 / (r.activeCmPer360 * (r.cfg.EffectiveDPI / cmPerInch))
	r.yawDeg = wrapAngleDeg(r.yawDeg + float64(s.DX)*dpc)
	r.pitchDeg = clampFloat(r.pitchDeg-float64(s.DY)*dpc*r.cfg.VerticalMultiplier, -maxPitchDeg, maxPitchDeg)
	if r.cfg.Drill == DrillRecoilBurst && s.LeftDown {
		r.recoilPullCm += math.Abs(float64(s.DY)) * cmPerInch / r.cfg.EffectiveDPI
	}
	if r.cfg.Drill == DrillTrackingStrafe && len(r.targets) > 0 {
		r.recordTrackSample(s.DTUs)
	}
	hit := s.LeftDown && !r.prevLeftDown && r.handleTriggerPull()
	r.prevLeftDown = s.LeftDown
	return hit
}
