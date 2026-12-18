package calibration

import "math"

const (
	minTrackingSamples    = 10
	jitterVarThreshold    = 0.12
	reversalRateThreshold = 0.15
	minDampingPct         = 3.0
	maxDampingPct         = 8.0
)

// AnalyzeTrackingJitter inspects raw mouse samples for velocity first-difference
// variance and high-frequency direction reversals, applying 3%-8% sensitivity
// damping (increasing cm/360) when thresholds are exceeded.
func AnalyzeTrackingJitter(samples []RawSample, currentCmPer360 float64) (TrackingTestResult, error) {
	if !isPositiveFinite(currentCmPer360) {
		return TrackingTestResult{}, ErrInvalidInput
	}
	speeds, reversals, transitions := extractKinematics(samples)
	if len(speeds) < minTrackingSamples {
		return TrackingTestResult{}, ErrInsufficientData
	}

	diffVar := normalizedVelocityDiffVariance(speeds)
	reversalRate := 0.0
	if transitions > 0 {
		reversalRate = float64(reversals) / float64(transitions)
	}

	dampingPct := computeDampingPct(diffVar, reversalRate)
	adjustedCm := currentCmPer360
	if dampingPct > 0 {
		adjustedCm = currentCmPer360 / (1.0 - dampingPct/100.0)
	}

	return TrackingTestResult{
		VelocityDiffVariance:  math.Round(diffVar*10000) / 10000,
		DirectionReversalRate: math.Round(reversalRate*10000) / 10000,
		DampingAppliedPct:     math.Round(dampingPct*100) / 100,
		AdjustedCmPer360:      math.Round(adjustedCm*100) / 100,
	}, nil
}

// AnalyzeVerticalPull evaluates uniform downward pull-down samples against a
// target vertical count rate, computing horizontal X-axis crosstalk drift and
// a recommended VerticalSensitivityMultiplier clamped to [0.70, 1.50].
func AnalyzeVerticalPull(samples []RawSample, targetPullRateCountsPerSec float64) (VerticalTestResult, error) {
	if !isPositiveFinite(targetPullRateCountsPerSec) {
		return VerticalTestResult{}, ErrInvalidInput
	}
	if len(samples) < minTrackingSamples {
		return VerticalTestResult{}, ErrInsufficientData
	}

	var sumDX, sumDY int64
	var totalUS uint64
	for _, s := range samples {
		sumDX += int64(s.DX)
		sumDY += int64(s.DY)
		totalUS += s.DTUs
	}
	if totalUS == 0 || sumDY == 0 {
		return VerticalTestResult{}, ErrInsufficientData
	}

	totalSec := float64(totalUS) / 1e6
	actualRate := math.Abs(float64(sumDY)) / totalSec
	rateRatio := actualRate / targetPullRateCountsPerSec
	crosstalkPct := (math.Abs(float64(sumDX)) / math.Abs(float64(sumDY))) * 100.0
	recMult := clampFloat(1.0/rateRatio, MinVerticalMultiplier, MaxVerticalMultiplier)

	return VerticalTestResult{
		AvgVerticalRateRatio:          math.Round(rateRatio*1000) / 1000,
		HorizontalCrosstalkPct:        math.Round(crosstalkPct*100) / 100,
		RecommendedVerticalMultiplier: math.Round(recMult*100) / 100,
	}, nil
}

func extractKinematics(samples []RawSample) ([]float64, int, int) {
	speeds := make([]float64, 0, len(samples))
	reversals := 0
	transitions := 0
	var prevDX, prevDY int32
	hasPrev := false

	for _, s := range samples {
		if s.DTUs == 0 {
			continue
		}
		dtSec := float64(s.DTUs) / 1e6
		speeds = append(speeds, math.Hypot(float64(s.DX), float64(s.DY))/dtSec)
		if s.DX == 0 && s.DY == 0 {
			continue
		}
		if hasPrev {
			transitions++
			dot := int64(s.DX)*int64(prevDX) + int64(s.DY)*int64(prevDY)
			if dot < 0 {
				reversals++
			}
		}
		prevDX, prevDY = s.DX, s.DY
		hasPrev = true
	}
	return speeds, reversals, transitions
}

func normalizedVelocityDiffVariance(speeds []float64) float64 {
	var sum float64
	for _, v := range speeds {
		sum += v
	}
	meanSpeed := sum / float64(len(speeds))
	if meanSpeed == 0 {
		return 0
	}

	diffs := make([]float64, len(speeds)-1)
	var diffMean float64
	for i := 1; i < len(speeds); i++ {
		d := (speeds[i] - speeds[i-1]) / meanSpeed
		diffs[i-1] = d
		diffMean += d
	}
	diffMean /= float64(len(diffs))

	var variance float64
	for _, d := range diffs {
		delta := d - diffMean
		variance += delta * delta
	}
	return variance / float64(len(diffs))
}

func computeDampingPct(diffVar, reversalRate float64) float64 {
	varExcess := math.Max(0, (diffVar-jitterVarThreshold)/jitterVarThreshold)
	revExcess := math.Max(0, (reversalRate-reversalRateThreshold)/reversalRateThreshold)
	excess := math.Max(varExcess, revExcess)
	if excess <= 0 {
		return 0
	}
	damping := minDampingPct + math.Min(1.0, excess)*(maxDampingPct-minDampingPct)
	return clampFloat(damping, minDampingPct, maxDampingPct)
}
