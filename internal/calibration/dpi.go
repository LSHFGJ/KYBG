package calibration

import (
	"errors"
	"math"
)

const (
	// CmPerInch is the exact metric conversion factor.
	CmPerInch = 2.54
	// DefaultGlideDistanceCm is the standard 10cm physical ruler test distance.
	DefaultGlideDistanceCm = 10.0

	minNominalDPI   = 100.0
	maxNominalDPI   = 32000.0
	minMeasuredDPI  = 50.0
	maxMeasuredDPI  = 50000.0
	minGlideCm      = 1.0
	maxGlideCm      = 100.0
	maxDeviationPct = 80.0
)

// ErrAnomalousDPI indicates the measured DPI or deviation is physically implausible.
var ErrAnomalousDPI = errors.New("calibration: anomalous DPI measurement")

// Calibrate10cmDPI computes effective DPI for the standard 10cm physical glide.
func Calibrate10cmDPI(totalCounts int64, nominalDPI float64) (DPITestResult, error) {
	return MeasureEffectiveDPI(totalCounts, DefaultGlideDistanceCm, nominalDPI)
}

// MeasureEffectiveDPI computes real effective DPI and deviation percentage
// from total raw mouse counts over a physical glide distance in centimeters.
func MeasureEffectiveDPI(totalCounts int64, distanceCm, nominalDPI float64) (DPITestResult, error) {
	if err := validateDPIInputs(totalCounts, distanceCm, nominalDPI); err != nil {
		return DPITestResult{}, err
	}
	distanceInches := distanceCm / CmPerInch
	measuredDPI := float64(totalCounts) / distanceInches
	deviationPct := ((measuredDPI - nominalDPI) / nominalDPI) * 100.0

	if measuredDPI < minMeasuredDPI || measuredDPI > maxMeasuredDPI {
		return DPITestResult{}, ErrAnomalousDPI
	}
	if math.Abs(deviationPct) > maxDeviationPct {
		return DPITestResult{}, ErrAnomalousDPI
	}

	return DPITestResult{
		NominalDPI:   nominalDPI,
		MeasuredDPI:  math.Round(measuredDPI*100) / 100,
		DeviationPct: math.Round(deviationPct*100) / 100,
		TotalCounts:  totalCounts,
		DistanceCm:   distanceCm,
	}, nil
}

func validateDPIInputs(totalCounts int64, distanceCm, nominalDPI float64) error {
	if totalCounts <= 0 {
		return ErrInvalidInput
	}
	if !isPositiveFinite(distanceCm) || distanceCm < minGlideCm || distanceCm > maxGlideCm {
		return ErrInvalidInput
	}
	if !isPositiveFinite(nominalDPI) || nominalDPI < minNominalDPI || nominalDPI > maxNominalDPI {
		return ErrInvalidInput
	}
	return nil
}
