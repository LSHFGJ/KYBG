package calibration

import (
	"encoding/json"
	"os"
)

// ScopeSpec describes one PUBG optic's internal FOV and pro-hybrid bias.
type ScopeSpec struct {
	Scope             ScopeType `json:"scope"`
	ININame           string    `json:"ini_name"`
	FixedHFOVDeg      float64   `json:"fixed_hfov_deg"`
	MinZoomHFOVDeg    float64   `json:"min_zoom_hfov_deg,omitempty"`
	UsesPlayerFOV     bool      `json:"uses_player_fov,omitempty"`
	TargetingFOVRatio float64   `json:"targeting_fov_ratio,omitempty"`
	ProHybridBoost    float64   `json:"pro_hybrid_boost"`
}

// WeaponRecoilSpec holds data-driven recoil parameters for 3D burst drills.
// Defaults are community-calibrated baselines and can be overridden with
// patch-exact unpacked PUBG JSON data via LoadPUBGSpecFile.
type WeaponRecoilSpec struct {
	ID                     string  `json:"id"`
	Name                   string  `json:"name"`
	RPM                    float64 `json:"rpm"`
	MagazineSize           int     `json:"magazine_size"`
	FirstShotVertMult      float64 `json:"first_shot_vert_mult"`
	VerticalKickDeg        float64 `json:"vertical_kick_deg"`
	HorizontalMaxDeg       float64 `json:"horizontal_max_deg"`
	ClimbAccelPerShot      float64 `json:"climb_accel_per_shot"`
	CrouchRecoilMultiplier float64 `json:"crouch_recoil_multiplier"`
	AttachmentVertMult     float64 `json:"attachment_vert_mult"`
	AttachmentHorizMult    float64 `json:"attachment_horiz_mult"`
	DefaultBurstRounds     int     `json:"default_burst_rounds"`
}

// MovementSpec holds realistic PUBG movement speeds for 3D tracking drills.
type MovementSpec struct {
	StrafeSpeedMPS  float64 `json:"strafe_speed_mps"`
	SprintSpeedMPS  float64 `json:"sprint_speed_mps"`
	VehicleSpeedMPS float64 `json:"vehicle_speed_mps"`
	StandHeightM    float64 `json:"stand_height_m"`
	HeadRadiusM     float64 `json:"head_radius_m"`
	TorsoWidthM     float64 `json:"torso_width_m"`
	TorsoHeightM    float64 `json:"torso_height_m"`
}

// PUBGSpec defines PUBG's input pipeline constants, optics, weapons, and targets.
type PUBGSpec struct {
	Source        string                      `json:"source"`
	InputYawScale float64                     `json:"input_yaw_scale"`
	BaseFOVRef    float64                     `json:"base_fov_ref"`
	SliderBaseLC  float64                     `json:"slider_base_lc"`
	SliderDivisor float64                     `json:"slider_divisor"`
	Scopes        map[ScopeType]ScopeSpec     `json:"scopes"`
	Weapons       map[string]WeaponRecoilSpec `json:"weapons"`
	Movement      MovementSpec                `json:"movement"`
	VerticalTiers []float64                   `json:"vertical_tiers"`
}

// DefaultPUBGSpec returns verified PUBG baseline engine parameters.
func DefaultPUBGSpec() PUBGSpec {
	return PUBGSpec{
		Source:        "baseline_verified_pubg_ue4",
		InputYawScale: 2.5,
		BaseFOVRef:    90.0,
		SliderBaseLC:  0.002,
		SliderDivisor: 50.0,
		Scopes:        defaultScopeSpecs(),
		Weapons:       defaultWeaponSpecs(),
		Movement: MovementSpec{
			StrafeSpeedMPS:  4.2,
			SprintSpeedMPS:  6.3,
			VehicleSpeedMPS: 22.0,
			StandHeightM:    1.78,
			HeadRadiusM:     0.115,
			TorsoWidthM:     0.46,
			TorsoHeightM:    0.72,
		},
		VerticalTiers: []float64{1.00, 1.10, 1.20},
	}
}

func defaultScopeSpecs() map[ScopeType]ScopeSpec {
	return map[ScopeType]ScopeSpec{
		ScopeGeneral:    {Scope: ScopeGeneral, ININame: "Normal", UsesPlayerFOV: true, ProHybridBoost: 1.00},
		ScopeTargeting:  {Scope: ScopeTargeting, ININame: "Targeting", UsesPlayerFOV: true, TargetingFOVRatio: 0.875, ProHybridBoost: 1.00},
		ScopeIronRedDot: {Scope: ScopeIronRedDot, ININame: "Scoping", FixedHFOVDeg: 70.0, ProHybridBoost: 1.00},
		Scope2x:         {Scope: Scope2x, ININame: "Scope2X", FixedHFOVDeg: 40.0, ProHybridBoost: 1.03},
		Scope3x:         {Scope: Scope3x, ININame: "Scope3X", FixedHFOVDeg: 26.67, ProHybridBoost: 1.08},
		Scope4x:         {Scope: Scope4x, ININame: "Scope4X", FixedHFOVDeg: 19.0, ProHybridBoost: 1.10},
		Scope6x:         {Scope: Scope6x, ININame: "Scope6X", FixedHFOVDeg: 13.33, MinZoomHFOVDeg: 26.67, ProHybridBoost: 1.06},
		Scope8x:         {Scope: Scope8x, ININame: "Scope8X", FixedHFOVDeg: 10.0, MinZoomHFOVDeg: 19.0, ProHybridBoost: 1.00},
		Scope15x:        {Scope: Scope15x, ININame: "Scope15X", FixedHFOVDeg: 6.66, MinZoomHFOVDeg: 13.33, ProHybridBoost: 1.00},
	}
}

func defaultWeaponSpecs() map[string]WeaponRecoilSpec {
	return map[string]WeaponRecoilSpec{
		"beryl": {
			ID: "beryl", Name: "Beryl M762 (Comp + Vert)",
			RPM: 700, MagazineSize: 40, FirstShotVertMult: 1.75,
			VerticalKickDeg: 0.62, HorizontalMaxDeg: 0.24, ClimbAccelPerShot: 0.014,
			CrouchRecoilMultiplier: 0.78, AttachmentVertMult: 0.72, AttachmentHorizMult: 0.85,
			DefaultBurstRounds: 16,
		},
		"aug": {
			ID: "aug", Name: "AUG A3 (Comp + Vert)",
			RPM: 720, MagazineSize: 40, FirstShotVertMult: 1.50,
			VerticalKickDeg: 0.50, HorizontalMaxDeg: 0.19, ClimbAccelPerShot: 0.010,
			CrouchRecoilMultiplier: 0.80, AttachmentVertMult: 0.72, AttachmentHorizMult: 0.85,
			DefaultBurstRounds: 16,
		},
		"mini14": {
			ID: "mini14", Name: "Mini14 (Comp)",
			RPM: 450, MagazineSize: 30, FirstShotVertMult: 1.25,
			VerticalKickDeg: 0.78, HorizontalMaxDeg: 0.14, ClimbAccelPerShot: 0.005,
			CrouchRecoilMultiplier: 0.82, AttachmentVertMult: 0.85, AttachmentHorizMult: 0.85,
			DefaultBurstRounds: 8,
		},
	}
}

// EffectiveHFOVDeg returns the active horizontal FOV in degrees for a scope.
func (s PUBGSpec) EffectiveHFOVDeg(playerFOV float64, scope ScopeType) (float64, error) {
	if !isPositiveFinite(playerFOV) || playerFOV < MinFOVDeg || playerFOV > MaxFOVDeg {
		return 0, ErrInvalidInput
	}
	sc, ok := s.Scopes[scope]
	if !ok {
		return 0, ErrInvalidInput
	}
	if sc.UsesPlayerFOV {
		if sc.TargetingFOVRatio > 0 {
			return playerFOV * sc.TargetingFOVRatio, nil
		}
		return playerFOV, nil
	}
	if !isPositiveFinite(sc.FixedHFOVDeg) || sc.FixedHFOVDeg >= 180 {
		return 0, ErrInvalidInput
	}
	return sc.FixedHFOVDeg, nil
}

// LoadPUBGSpecFile overlays custom unpacked JSON fields on top of DefaultPUBGSpec.
func LoadPUBGSpecFile(path string) (PUBGSpec, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return PUBGSpec{}, err
	}
	return ParsePUBGSpecJSON(data)
}

// ParsePUBGSpecJSON merges a JSON spec override onto DefaultPUBGSpec.
func ParsePUBGSpecJSON(data []byte) (PUBGSpec, error) {
	spec := DefaultPUBGSpec()
	var override PUBGSpec
	if err := json.Unmarshal(data, &override); err != nil {
		return PUBGSpec{}, err
	}
	mergePUBGSpec(&spec, override)
	if !isPositiveFinite(spec.InputYawScale) || !isPositiveFinite(spec.BaseFOVRef) ||
		!isPositiveFinite(spec.SliderBaseLC) || !isPositiveFinite(spec.SliderDivisor) {
		return PUBGSpec{}, ErrInvalidInput
	}
	return spec, nil
}

func mergePUBGSpec(dst *PUBGSpec, src PUBGSpec) {
	if src.Source != "" {
		dst.Source = src.Source
	}
	if src.InputYawScale > 0 {
		dst.InputYawScale = src.InputYawScale
	}
	if src.BaseFOVRef > 0 {
		dst.BaseFOVRef = src.BaseFOVRef
	}
	if src.SliderBaseLC > 0 {
		dst.SliderBaseLC = src.SliderBaseLC
	}
	if src.SliderDivisor > 0 {
		dst.SliderDivisor = src.SliderDivisor
	}
	for k, v := range src.Scopes {
		dst.Scopes[k] = v
	}
	for k, v := range src.Weapons {
		dst.Weapons[k] = v
	}
	if len(src.VerticalTiers) > 0 {
		dst.VerticalTiers = src.VerticalTiers
	}
	mergeMovement(&dst.Movement, src.Movement)
}

func mergeMovement(dst *MovementSpec, src MovementSpec) {
	if src.StrafeSpeedMPS > 0 {
		dst.StrafeSpeedMPS = src.StrafeSpeedMPS
	}
	if src.SprintSpeedMPS > 0 {
		dst.SprintSpeedMPS = src.SprintSpeedMPS
	}
	if src.VehicleSpeedMPS > 0 {
		dst.VehicleSpeedMPS = src.VehicleSpeedMPS
	}
	if src.StandHeightM > 0 {
		dst.StandHeightM = src.StandHeightM
	}
	if src.HeadRadiusM > 0 {
		dst.HeadRadiusM = src.HeadRadiusM
	}
	if src.TorsoWidthM > 0 {
		dst.TorsoWidthM = src.TorsoWidthM
	}
	if src.TorsoHeightM > 0 {
		dst.TorsoHeightM = src.TorsoHeightM
	}
}
