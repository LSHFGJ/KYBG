package calibration

import "math"

const (
	// pubgSensConstant relates cm/360 = pubgSensConstant / (DPI * 10^((sens-50)/50)).
	// At sens=50 and 800 DPI, cm/360 is 24.47 cm.
	pubgSensConstant = 19576.0
	pubgSensMin      = 0.0
	pubgSensMax      = 100.0
	degToRad         = math.Pi / 180.0
	radToDeg         = 180.0 / math.Pi
)

var scopeMagnification = map[ScopeType]float64{
	ScopeGeneral:    1.0,
	ScopeTargeting:  1.15,
	ScopeIronRedDot: 1.33,
	Scope2x:         2.0,
	Scope3x:         3.0,
	Scope4x:         4.0,
	Scope6x:         6.0,
	Scope8x:         8.0,
	Scope15x:        15.0,
}

var modeFraction = map[MonitorDistanceMode]float64{
	MonitorDistance0:   0.0,
	MonitorDistance75:  0.75,
	MonitorDistance100: 1.0,
}

// VerticalFOVDeg computes vertical FOV in degrees from horizontal FOV and aspect ratio.
func VerticalFOVDeg(hfovDeg, aspectRatio float64) (float64, error) {
	if !isPositiveFinite(hfovDeg) || hfovDeg >= 180.0 || !isPositiveFinite(aspectRatio) {
		return 0, ErrInvalidInput
	}
	halfHRad := (hfovDeg * 0.5) * degToRad
	halfVRad := math.Atan(math.Tan(halfHRad) / aspectRatio)
	return (2.0 * halfVRad) * radToDeg, nil
}

// ScopeHorizontalFOVDeg returns the zoomed horizontal FOV in degrees for a scope.
func ScopeHorizontalFOVDeg(baseHFOVDeg float64, scope ScopeType) (float64, error) {
	mag, ok := scopeMagnification[scope]
	if !ok {
		return 0, ErrInvalidInput
	}
	if !isPositiveFinite(baseHFOVDeg) || baseHFOVDeg >= 180.0 {
		return 0, ErrInvalidInput
	}
	halfBase := (baseHFOVDeg * 0.5) * degToRad
	halfZoom := math.Atan(math.Tan(halfBase) / mag)
	return (2.0 * halfZoom) * radToDeg, nil
}

// ScopeZoomScale computes the cm/360 multiplier for a scope under the given
// monitor-distance matching mode relative to hipfire (General).
func ScopeZoomScale(baseHFOVDeg float64, scope ScopeType, mode MonitorDistanceMode) (float64, error) {
	mag, ok := scopeMagnification[scope]
	if !ok {
		return 0, ErrInvalidInput
	}
	frac, ok := modeFraction[mode]
	if !ok {
		return 0, ErrInvalidInput
	}
	if !isPositiveFinite(baseHFOVDeg) || baseHFOVDeg >= 180.0 {
		return 0, ErrInvalidInput
	}
	if frac == 0.0 || mag == 1.0 {
		return mag, nil
	}
	tanBase := math.Tan((baseHFOVDeg * 0.5) * degToRad)
	tanScope := tanBase / mag
	return math.Atan(frac*tanBase) / math.Atan(frac*tanScope), nil
}

// CmPer360ToPUBGSens converts physical cm/360 and effective DPI into PUBG's
// 0-100 sensitivity scale, rounded to 1 decimal place.
func CmPer360ToPUBGSens(cmPer360, dpi float64) (float64, error) {
	if !isPositiveFinite(cmPer360) || !isPositiveFinite(dpi) {
		return 0, ErrInvalidInput
	}
	mult := pubgSensConstant / (dpi * cmPer360)
	raw := 50.0 + 50.0*math.Log10(mult)
	clamped := clampFloat(raw, pubgSensMin, pubgSensMax)
	return math.Round(clamped*10.0) / 10.0, nil
}

// PUBGSensToCmPer360 performs the inverse lookup from PUBG 0-100 sensitivity
// and effective DPI back to physical cm/360.
func PUBGSensToCmPer360(sens, dpi float64) (float64, error) {
	if math.IsNaN(sens) || math.IsInf(sens, 0) || sens < pubgSensMin || sens > pubgSensMax {
		return 0, ErrInvalidInput
	}
	if !isPositiveFinite(dpi) {
		return 0, ErrInvalidInput
	}
	mult := math.Pow(10.0, (sens-50.0)/50.0)
	cmPer360 := pubgSensConstant / (dpi * mult)
	return math.Round(cmPer360*100.0) / 100.0, nil
}

// MigrateSensitivity converts a PUBG sensitivity value from oldDPI to newDPI
// while preserving the exact physical cm/360.
func MigrateSensitivity(sens, oldDPI, newDPI float64) (float64, error) {
	cmPer360, err := PUBGSensToCmPer360(sens, oldDPI)
	if err != nil {
		return 0, err
	}
	return CmPer360ToPUBGSens(cmPer360, newDPI)
}

// BuildPUBGProfile computes a full PUBG sensitivity profile from physical input,
// base hipfire cm/360, and the chosen monitor-distance scaling mode.
func BuildPUBGProfile(input CalibrationInput, baseCmPer360 float64, mode MonitorDistanceMode) (PUBGSensitivityProfile, error) {
	if err := input.Validate(); err != nil {
		return PUBGSensitivityProfile{}, err
	}
	if !isPositiveFinite(baseCmPer360) {
		return PUBGSensitivityProfile{}, ErrInvalidInput
	}
	scopes := []ScopeType{
		ScopeGeneral, ScopeTargeting, ScopeIronRedDot,
		Scope2x, Scope3x, Scope4x, Scope6x, Scope8x, Scope15x,
	}
	values := make(map[ScopeType]float64, len(scopes))
	for _, sc := range scopes {
		scale, err := ScopeZoomScale(input.FOV, sc, mode)
		if err != nil {
			return PUBGSensitivityProfile{}, err
		}
		mag := scopeMagnification[sc]
		// PUBG's in-game scope sliders already apply 1/mag focal scaling internally.
		sliderCm := baseCmPer360 * (scale / mag)
		sens, err := CmPer360ToPUBGSens(sliderCm, input.MeasuredDPI)
		if err != nil {
			return PUBGSensitivityProfile{}, err
		}
		values[sc] = sens
	}

	return PUBGSensitivityProfile{
		General:            values[ScopeGeneral],
		Targeting:          values[ScopeTargeting],
		IronRedDot:         values[ScopeIronRedDot],
		Scope2x:            values[Scope2x],
		Scope3x:            values[Scope3x],
		Scope4x:            values[Scope4x],
		Scope6x:            values[Scope6x],
		Scope8x:            values[Scope8x],
		Scope15x:           values[Scope15x],
		VerticalMultiplier: 1.0,
		BaseCmPer360:       math.Round(baseCmPer360*100.0) / 100.0,
		AimStyle:           ClassifyAimStyle(baseCmPer360),
	}, nil
}
