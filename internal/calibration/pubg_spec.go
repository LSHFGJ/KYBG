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
// Defaults are calibrated from unpacked PUBG 2026-12 WeaponGunData,
// WeaponTrajectoryData (RecoilConfig), C_Recoil_* curves, and AttachmentData.
type WeaponRecoilSpec struct {
	ID                      string     `json:"id"`
	Name                    string     `json:"name"`
	RPM                     float64    `json:"rpm"`
	MagazineSize            int        `json:"magazine_size"`
	FirstShotVertMult       float64    `json:"first_shot_vert_mult"`
	VerticalKickDeg         float64    `json:"vertical_kick_deg"`
	HorizontalMaxDeg        float64    `json:"horizontal_max_deg"`
	RecoilValueClimb        float64    `json:"recoil_value_climb,omitempty"`
	RecoilValueFall         float64    `json:"recoil_value_fall,omitempty"`
	VerticalRecoilMax       float64    `json:"vertical_recoil_max,omitempty"`
	VerticalRecoilVariation float64    `json:"vertical_recoil_variation,omitempty"`
	HorizontalTendency      float64    `json:"horizontal_tendency,omitempty"`
	HorizontalMinScalar     float64    `json:"horizontal_min_scalar,omitempty"`
	BulletsPerSwitch        int        `json:"bullets_per_switch,omitempty"`
	RecoilSpeedVertical     float64    `json:"recoil_speed_vertical,omitempty"`
	RecoverySpeedVertical   float64    `json:"recovery_speed_vertical,omitempty"`
	ClimbAccelPerShot       float64    `json:"climb_accel_per_shot"`
	CrouchRecoilMultiplier  float64    `json:"crouch_recoil_multiplier"`
	AttachmentVertMult      float64    `json:"attachment_vert_mult"`
	AttachmentHorizMult     float64    `json:"attachment_horiz_mult"`
	DefaultBurstRounds      int        `json:"default_burst_rounds"`
	RecoilCurveHoriz        []CurveKey `json:"recoil_curve_horiz,omitempty"`
	RecoilCurveVert         []CurveKey `json:"recoil_curve_vert,omitempty"`
	RecoilCurveExtra        []CurveKey `json:"recoil_curve_extra,omitempty"`
}

// MovementSpec holds PUBG movement speeds and character dimensions for 3D drills.
type MovementSpec struct {
	StrafeSpeedMPS  float64 `json:"strafe_speed_mps"`
	SprintSpeedMPS  float64 `json:"sprint_speed_mps"`
	VehicleSpeedMPS float64 `json:"vehicle_speed_mps"`
	StandHeightM    float64 `json:"stand_height_m"`
	HeadRadiusM     float64 `json:"head_radius_m"`
	TorsoWidthM     float64 `json:"torso_width_m"`
	TorsoHeightM    float64 `json:"torso_height_m"`
}

// PUBGSpec defines PUBG's input pipeline constants, curves, optics, weapons, and targets.
type PUBGSpec struct {
	Source                string                      `json:"source"`
	InputYawScale         float64                     `json:"input_yaw_scale"`
	BaseFOVRef            float64                     `json:"base_fov_ref"`
	SliderBaseLC          float64                     `json:"slider_base_lc"`
	SliderDivisor         float64                     `json:"slider_divisor"`
	MouseSensitivityCurve []CurveKey                  `json:"mouse_sensitivity_curve,omitempty"`
	Scopes                map[ScopeType]ScopeSpec     `json:"scopes"`
	Weapons               map[string]WeaponRecoilSpec `json:"weapons"`
	Movement              MovementSpec                `json:"movement"`
	VerticalTiers         []float64                   `json:"vertical_tiers"`
}

// DefaultPUBGSpec returns verified PUBG 2026-12 engine parameters and UE4 curves.
func DefaultPUBGSpec() PUBGSpec {
	return PUBGSpec{
		Source:                "pubg_ue4_2026_12_curves",
		InputYawScale:         2.5,
		BaseFOVRef:            1.0 / 0.011110, // DefaultInput.ini FOVScale=0.011110
		SliderBaseLC:          0.002,
		SliderDivisor:         50.0,
		MouseSensitivityCurve: defaultMouseSensitivityCurve(),
		Scopes:                defaultScopeSpecs(),
		Weapons:               defaultWeaponSpecs(),
		Movement: MovementSpec{
			StrafeSpeedMPS:  4.50, // 600 cm/s * 0.75 (Curve_Move_Stand_Run @ 90 deg)
			SprintSpeedMPS:  6.00, // PlayerPawn_v2 base run/sprint 600 cm/s
			VehicleSpeedMPS: 25.0, // Typical UAZ/Dacia combat cruise ~90 km/h
			StandHeightM:    1.80, // CollisionCylinder CapsuleHalfHeight 90 cm
			HeadRadiusM:     0.115,
			TorsoWidthM:     0.44, // Hit_Stand CapsuleRadius 44 cm
			TorsoHeightM:    0.72,
		},
		VerticalTiers: []float64{1.00, 1.10, 1.20},
	}
}

func defaultScopeSpecs() map[ScopeType]ScopeSpec {
	return map[ScopeType]ScopeSpec{
		ScopeGeneral:    {Scope: ScopeGeneral, ININame: "Normal", UsesPlayerFOV: true, ProHybridBoost: 1.00},
		ScopeTargeting:  {Scope: ScopeTargeting, ININame: "Targeting", FixedHFOVDeg: 60.0, ProHybridBoost: 1.00},
		ScopeIronRedDot: {Scope: ScopeIronRedDot, ININame: "Scoping", FixedHFOVDeg: 70.0, ProHybridBoost: 1.00},
		Scope2x:         {Scope: Scope2x, ININame: "Scope2X", FixedHFOVDeg: 40.0, ProHybridBoost: 1.03},
		Scope3x:         {Scope: Scope3x, ININame: "Scope3X", FixedHFOVDeg: 26.666666, ProHybridBoost: 1.08},
		Scope4x:         {Scope: Scope4x, ININame: "Scope4X", FixedHFOVDeg: 19.0, ProHybridBoost: 1.10},
		Scope6x:         {Scope: Scope6x, ININame: "Scope6X", FixedHFOVDeg: 13.333333, MinZoomHFOVDeg: 26.666699, ProHybridBoost: 1.06},
		Scope8x:         {Scope: Scope8x, ININame: "Scope8X", FixedHFOVDeg: 10.0, MinZoomHFOVDeg: 20.0, ProHybridBoost: 1.00},
		Scope15x:        {Scope: Scope15x, ININame: "Scope15X", FixedHFOVDeg: 6.666667, MinZoomHFOVDeg: 13.333334, ProHybridBoost: 1.00},
	}
}

func defaultWeaponSpecs() map[string]WeaponRecoilSpec {
	curves := defaultWeaponRecoilCurves()
	weapons := map[string]WeaponRecoilSpec{
		"beryl": {
			ID: "beryl", Name: "Beryl M762 (Comp + Vert)",
			RPM: 60.0 / 0.085714, MagazineSize: 40, FirstShotVertMult: 1.0,
			VerticalKickDeg: 0.60, HorizontalMaxDeg: 0.36,
			RecoilValueClimb: 0.65, RecoilValueFall: 2.15, VerticalRecoilMax: 8.0, VerticalRecoilVariation: 0.10,
			HorizontalTendency: -0.10, HorizontalMinScalar: 0.50, BulletsPerSwitch: 2,
			RecoilSpeedVertical: 16.5, RecoverySpeedVertical: 8.2, ClimbAccelPerShot: 0.016,
			CrouchRecoilMultiplier: 0.88, AttachmentVertMult: 0.7225, AttachmentHorizMult: 0.90,
			DefaultBurstRounds: 16,
		},
		"aug": {
			ID: "aug", Name: "AUG A3 (Comp + Vert)",
			RPM: 60.0 / 0.083333, MagazineSize: 40, FirstShotVertMult: 1.0,
			VerticalKickDeg: 0.415, HorizontalMaxDeg: 0.3078,
			RecoilValueClimb: 0.65, RecoilValueFall: 2.10, VerticalRecoilMax: 7.0, VerticalRecoilVariation: 0.10,
			HorizontalTendency: -0.05, HorizontalMinScalar: 0.40, BulletsPerSwitch: 2,
			RecoilSpeedVertical: 10.0, RecoverySpeedVertical: 6.0, ClimbAccelPerShot: 0.011,
			CrouchRecoilMultiplier: 0.86, AttachmentVertMult: 0.7225, AttachmentHorizMult: 0.90,
			DefaultBurstRounds: 16,
		},
		"hk416": {
			ID: "hk416", Name: "M416 (Comp + Vert)",
			RPM: 60.0 / 0.0857, MagazineSize: 40, FirstShotVertMult: 1.0,
			VerticalKickDeg: 0.36, HorizontalMaxDeg: 0.3515,
			RecoilValueClimb: 0.70, RecoilValueFall: 2.10, VerticalRecoilMax: 7.0, VerticalRecoilVariation: 0.10,
			HorizontalTendency: -0.10, HorizontalMinScalar: 0.40, BulletsPerSwitch: 2,
			RecoilSpeedVertical: 12.0, RecoverySpeedVertical: 7.0, ClimbAccelPerShot: 0.010,
			CrouchRecoilMultiplier: 0.84, AttachmentVertMult: 0.7225, AttachmentHorizMult: 0.90,
			DefaultBurstRounds: 16,
		},
		"mini14": {
			ID: "mini14", Name: "Mini14 (SR Comp)",
			RPM: 60.0 / 0.181818, MagazineSize: 30, FirstShotVertMult: 1.0,
			VerticalKickDeg: 0.35, HorizontalMaxDeg: 0.35,
			RecoilValueClimb: 1.20, RecoilValueFall: 3.00, VerticalRecoilMax: 3.15, VerticalRecoilVariation: 0.10,
			HorizontalTendency: 0.15, HorizontalMinScalar: 0.30, BulletsPerSwitch: 1,
			RecoilSpeedVertical: 11.2, RecoverySpeedVertical: 9.0, ClimbAccelPerShot: 0.005,
			CrouchRecoilMultiplier: 0.75, AttachmentVertMult: 0.80, AttachmentHorizMult: 0.80,
			DefaultBurstRounds: 8,
		},
	}
	for id, b := range curves {
		w := weapons[id]
		w.RecoilCurveHoriz, w.RecoilCurveVert, w.RecoilCurveExtra = b.horiz, b.vert, b.extra
		weapons[id] = w
	}
	return weapons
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
	mergeSpecScalars(dst, src)
	if len(src.MouseSensitivityCurve) >= 2 {
		dst.MouseSensitivityCurve = src.MouseSensitivityCurve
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

func mergeSpecScalars(dst *PUBGSpec, src PUBGSpec) {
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
