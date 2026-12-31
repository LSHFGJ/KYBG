package calibration

import "math"

const (
	// CmPerInch is the exact metric length of one international inch.
	CmPerInch = 2.54

	pubgSensMin = 0.0
	pubgSensMax = 100.0

	wristMaxCmPer360  = 25.0
	hybridMaxCmPer360 = 45.0
)

// ProfileOptions configures how BuildProfile derives zoomed scope sensitivities.
type ProfileOptions struct {
	BaseCmPer360       float64
	VerticalMultiplier float64
	Strategy           ScopeStrategy
}

// SliderToLC converts a PUBG 0-100 sensitivity slider to LastConvertedMouseSensitivity.
// When spec.MouseSensitivityCurve is populated, it evaluates PUBG's exact UE4 FRichCurve.
func SliderToLC(spec PUBGSpec, slider float64) (float64, error) {
	if err := validateSliderSpec(spec); err != nil {
		return 0, err
	}
	if !isFinite(slider) || slider < pubgSensMin || slider > pubgSensMax {
		return 0, ErrInvalidInput
	}
	if len(spec.MouseSensitivityCurve) >= 2 {
		return EvalRichCurve(spec.MouseSensitivityCurve, slider), nil
	}
	return spec.SliderBaseLC * math.Pow(10, slider/spec.SliderDivisor), nil
}

// LCToSlider converts LastConvertedMouseSensitivity to a clamped PUBG 0-100 slider.
func LCToSlider(spec PUBGSpec, lc float64) (float64, error) {
	if err := validateSliderSpec(spec); err != nil {
		return 0, err
	}
	if !isPositiveFinite(lc) {
		return 0, ErrInvalidInput
	}
	if len(spec.MouseSensitivityCurve) >= 2 {
		return InvertRichCurve(spec.MouseSensitivityCurve, lc, pubgSensMin, pubgSensMax), nil
	}
	raw := spec.SliderDivisor * math.Log10(lc/spec.SliderBaseLC)
	return clampFloat(raw, pubgSensMin, pubgSensMax), nil
}

// YawDegPerCount returns horizontal yaw degrees rotated per mouse count.
func YawDegPerCount(spec PUBGSpec, slider, hfovDeg float64) (float64, error) {
	if err := validateFOVSpec(spec, hfovDeg); err != nil {
		return 0, err
	}
	lc, err := SliderToLC(spec, slider)
	if err != nil {
		return 0, err
	}
	return lc * spec.InputYawScale * (hfovDeg / spec.BaseFOVRef), nil
}

// SliderToCmPer360 computes physical cm per 360-degree turn for a slider, DPI, and HFOV.
func SliderToCmPer360(spec PUBGSpec, slider, dpi, hfovDeg float64) (float64, error) {
	if !isPositiveFinite(dpi) {
		return 0, ErrInvalidInput
	}
	yaw, err := YawDegPerCount(spec, slider, hfovDeg)
	if err != nil {
		return 0, err
	}
	if !isPositiveFinite(yaw) {
		return 0, ErrInvalidInput
	}
	return (360.0 * CmPerInch) / (dpi * yaw), nil
}

// CmPer360ToSlider solves the PUBG slider (1 decimal) and LastConverted value (6 decimals)
// needed to match target cmPer360 at the specified DPI and horizontal FOV.
func CmPer360ToSlider(spec PUBGSpec, cmPer360, dpi, hfovDeg float64) (float64, float64, error) {
	if err := validateFOVSpec(spec, hfovDeg); err != nil {
		return 0, 0, err
	}
	if !isPositiveFinite(cmPer360) || !isPositiveFinite(dpi) {
		return 0, 0, ErrInvalidInput
	}
	denom := dpi * cmPer360 * spec.InputYawScale * (hfovDeg / spec.BaseFOVRef)
	if !isPositiveFinite(denom) {
		return 0, 0, ErrInvalidInput
	}
	lc := (360.0 * CmPerInch) / denom
	minLC, err := SliderToLC(spec, pubgSensMin)
	if err != nil {
		return 0, 0, err
	}
	maxLC, err := SliderToLC(spec, pubgSensMax)
	if err != nil {
		return 0, 0, err
	}
	lc = clampFloat(lc, minLC, maxLC)
	slider, err := LCToSlider(spec, lc)
	if err != nil {
		return 0, 0, err
	}
	return roundTo(slider, 1), roundTo(lc, 6), nil
}

// MigrateSensitivity preserves exact cm/360 when changing mouse DPI.
// Because HFOV cancels out of the DPI ratio, the result is HFOV-invariant.
func MigrateSensitivity(spec PUBGSpec, slider, oldDPI, newDPI float64) (float64, error) {
	if !isPositiveFinite(oldDPI) || !isPositiveFinite(newDPI) {
		return 0, ErrInvalidInput
	}
	oldLC, err := SliderToLC(spec, slider)
	if err != nil {
		return 0, err
	}
	newLC := oldLC * (oldDPI / newDPI)
	return LCToSlider(spec, newLC)
}

// VerticalFOVDeg converts horizontal FOV (degrees) to vertical FOV for an aspect ratio.
func VerticalFOVDeg(hfovDeg, aspectRatio float64) (float64, error) {
	if !isPositiveFinite(hfovDeg) || hfovDeg >= 180.0 || !isPositiveFinite(aspectRatio) {
		return 0, ErrInvalidInput
	}
	halfRad := (hfovDeg / 2.0) * (math.Pi / 180.0)
	vfovRad := 2.0 * math.Atan(math.Tan(halfRad)/aspectRatio)
	return vfovRad * (180.0 / math.Pi), nil
}

// ClassifyAimStyle categorizes aiming ergonomics from physical cm/360.
func ClassifyAimStyle(cmPer360 float64) AimStyle {
	if cmPer360 < wristMaxCmPer360 {
		return AimStyleWrist
	}
	if cmPer360 <= hybridMaxCmPer360 {
		return AimStyleHybrid
	}
	return AimStyleArm
}

// BuildProfile computes PUBG slider and LastConverted values for all 9 scope slots.
func BuildProfile(spec PUBGSpec, input CalibrationInput, opts ProfileOptions) (PUBGSensitivityProfile, error) {
	if err := input.Validate(); err != nil {
		return PUBGSensitivityProfile{}, err
	}
	if !isPositiveFinite(opts.BaseCmPer360) {
		return PUBGSensitivityProfile{}, ErrInvalidInput
	}
	strategy, vertMult, err := normalizeProfileOptions(opts)
	if err != nil {
		return PUBGSensitivityProfile{}, err
	}
	dpi := input.EffectiveDPI()
	genSlider, genLC, err := CmPer360ToSlider(spec, opts.BaseCmPer360, dpi, input.FOV)
	if err != nil {
		return PUBGSensitivityProfile{}, err
	}
	general := ScopeSlotValue{
		Scope: ScopeGeneral, Slider: genSlider, LastConverted: genLC,
		HFOVDeg: input.FOV, CmPer360: opts.BaseCmPer360,
	}
	slots, err := buildAllScopeSlots(spec, input, profileSolveCtx{
		dpi: dpi, baseCm: opts.BaseCmPer360, strategy: strategy, general: general,
	})
	if err != nil {
		return PUBGSensitivityProfile{}, err
	}
	return PUBGSensitivityProfile{
		Strategy:           strategy,
		FPPFOV:             input.FOV,
		EffectiveDPI:       dpi,
		BaseCmPer360:       opts.BaseCmPer360,
		VerticalMultiplier: vertMult,
		AimStyle:           ClassifyAimStyle(opts.BaseCmPer360),
		Slots:              slots,
	}, nil
}

type profileSolveCtx struct {
	dpi      float64
	baseCm   float64
	strategy ScopeStrategy
	general  ScopeSlotValue
}

func normalizeProfileOptions(opts ProfileOptions) (ScopeStrategy, float64, error) {
	strategy := opts.Strategy
	if strategy == "" {
		strategy = StrategyMDV0
	}
	switch strategy {
	case StrategyNativeUniform, StrategyMDV0, StrategyProHybrid:
	default:
		return "", 0, ErrInvalidInput
	}
	vertMult := opts.VerticalMultiplier
	if vertMult == 0 {
		vertMult = 1.0
	}
	if !isFinite(vertMult) {
		return "", 0, ErrInvalidInput
	}
	return strategy, clampFloat(vertMult, MinVerticalMultiplier, MaxVerticalMultiplier), nil
}

func buildAllScopeSlots(spec PUBGSpec, input CalibrationInput, ctx profileSolveCtx) (map[ScopeType]ScopeSlotValue, error) {
	slots := make(map[ScopeType]ScopeSlotValue, len(AllScopes))
	slots[ScopeGeneral] = ctx.general
	for _, scope := range AllScopes {
		if scope == ScopeGeneral {
			continue
		}
		slot, err := buildScopeSlot(spec, input.FOV, scope, ctx)
		if err != nil {
			return nil, err
		}
		slots[scope] = slot
	}
	return slots, nil
}

func buildScopeSlot(spec PUBGSpec, baseFOV float64, scope ScopeType, ctx profileSolveCtx) (ScopeSlotValue, error) {
	hfov, err := spec.EffectiveHFOVDeg(baseFOV, scope)
	if err != nil {
		return ScopeSlotValue{}, err
	}
	if ctx.strategy == StrategyNativeUniform {
		return ScopeSlotValue{
			Scope:         scope,
			Slider:        ctx.general.Slider,
			LastConverted: ctx.general.LastConverted,
			HFOVDeg:       hfov,
			CmPer360:      ctx.baseCm * (baseFOV / hfov),
		}, nil
	}
	targetCm := mdv0TargetCm(ctx.baseCm, baseFOV, hfov)
	if ctx.strategy == StrategyProHybrid {
		boost := spec.Scopes[scope].ProHybridBoost
		if isPositiveFinite(boost) {
			targetCm /= boost
		}
	}
	slider, lc, err := CmPer360ToSlider(spec, targetCm, ctx.dpi, hfov)
	if err != nil {
		return ScopeSlotValue{}, err
	}
	return ScopeSlotValue{
		Scope:         scope,
		Slider:        slider,
		LastConverted: lc,
		HFOVDeg:       hfov,
		CmPer360:      targetCm,
	}, nil
}

func mdv0TargetCm(baseCm, baseFOV, scopeFOV float64) float64 {
	const d2r = math.Pi / 180.0
	return baseCm * (math.Tan((baseFOV/2.0)*d2r) / math.Tan((scopeFOV/2.0)*d2r))
}

func validateSliderSpec(spec PUBGSpec) error {
	if !isPositiveFinite(spec.SliderBaseLC) || !isPositiveFinite(spec.SliderDivisor) {
		return ErrInvalidInput
	}
	return nil
}

func validateFOVSpec(spec PUBGSpec, hfovDeg float64) error {
	if !isPositiveFinite(spec.InputYawScale) || !isPositiveFinite(spec.BaseFOVRef) {
		return ErrInvalidInput
	}
	if !isPositiveFinite(hfovDeg) || hfovDeg >= 180.0 {
		return ErrInvalidInput
	}
	return nil
}
