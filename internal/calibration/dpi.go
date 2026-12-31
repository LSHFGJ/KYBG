package calibration

import "math"

const (
	cmPerInch        = 2.54
	defaultRulerCm   = 10.0
	minPlausibleDPI  = 50.0
	maxPlausibleDPI  = 50000.0
	dpiDecimalPlaces = 1
	pctDecimalPlaces = 2
)

// MeasureEffectiveDPI computes the measured mouse DPI from raw counts moved
// over a known physical distance in centimeters.
func MeasureEffectiveDPI(totalCounts int64, distanceCm, nominalDPI float64) (DPITestResult, error) {
	if totalCounts <= 0 || !isPositiveFinite(distanceCm) || !isPositiveFinite(nominalDPI) {
		return DPITestResult{}, ErrInvalidInput
	}
	inches := distanceCm / cmPerInch
	measured := float64(totalCounts) / inches
	if !isPositiveFinite(measured) || measured < minPlausibleDPI || measured > maxPlausibleDPI {
		return DPITestResult{}, ErrAnomalousDPI
	}
	deviationPct := (measured - nominalDPI) / nominalDPI * 100.0
	return DPITestResult{
		NominalDPI:   nominalDPI,
		MeasuredDPI:  roundTo(measured, dpiDecimalPlaces),
		DeviationPct: roundTo(deviationPct, pctDecimalPlaces),
		TotalCounts:  totalCounts,
		DistanceCm:   distanceCm,
	}, nil
}

// Calibrate10cmDPI computes effective DPI using the standard 10 cm ruler swipe.
func Calibrate10cmDPI(totalCounts int64, nominalDPI float64) (DPITestResult, error) {
	return MeasureEffectiveDPI(totalCounts, defaultRulerCm, nominalDPI)
}

// DPIRulerSession accumulates live raw horizontal counts during a ruler swipe.
type DPIRulerSession struct {
	nominalDPI  float64
	distanceCm  float64
	totalCounts int64
	active      bool
}

// Start begins a new interactive DPI ruler measurement.
func (r *DPIRulerSession) Start(nominalDPI, distanceCm float64) {
	r.nominalDPI = nominalDPI
	r.distanceCm = distanceCm
	r.totalCounts = 0
	r.active = true
}

// AddSample accumulates horizontal displacement while the session is active.
func (r *DPIRulerSession) AddSample(s RawSample) {
	if !r.active {
		return
	}
	r.totalCounts += int64(s.DX)
}

// TotalCounts returns the absolute accumulated raw count total.
func (r *DPIRulerSession) TotalCounts() int64 {
	return absInt64(r.totalCounts)
}

// Finish ends the session and computes the resulting DPI measurement.
func (r *DPIRulerSession) Finish() (DPITestResult, error) {
	r.active = false
	return MeasureEffectiveDPI(r.TotalCounts(), r.distanceCm, r.nominalDPI)
}

// Reset clears the accumulated count and marks the session inactive.
func (r *DPIRulerSession) Reset() {
	r.nominalDPI = 0
	r.distanceCm = 0
	r.totalCounts = 0
	r.active = false
}

func absInt64(v int64) int64 {
	if v == math.MinInt64 {
		return math.MaxInt64
	}
	if v < 0 {
		return -v
	}
	return v
}
