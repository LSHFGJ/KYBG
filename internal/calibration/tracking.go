package calibration

import "math"

const (
	trackingBinUs        = 10000.0
	trackingBinHz        = 100.0
	minTrackingBins      = 4
	minTargetSpeedDegBin = 1e-4
	maxScaleDelta        = 0.08
	lagDeltaGain         = 0.025
	jitterPenaltyStart   = 0.25
	jitterPenaltyGain    = 0.02
	maxJitterPenalty     = 0.04
)

// TrackingFrame represents one raw tracking sample with frame delta time.
type TrackingFrame struct {
	TargetYawDeg    float64
	TargetPitchDeg  float64
	AimYawDeg       float64
	AimPitchDeg     float64
	TargetRadiusDeg float64
	DTUs            uint64
}

type trackingSample struct {
	timeUs      float64
	targetYaw   float64
	targetPitch float64
	aimYaw      float64
	aimPitch    float64
	radius      float64
}

// AnalyzeTracking resamples irregular polling frames onto uniform 10 ms bins
// (100 Hz) and computes polling-rate-invariant accuracy, lag, and jitter metrics.
// LagBiasDeg is positive when aim trails behind target motion and negative when
// leading ahead. SuggestedScaleDelta is positive to speed up and negative to slow down.
func AnalyzeTracking(frames []TrackingFrame) (TrackingAnalysis, error) {
	if len(frames) < 2 {
		return TrackingAnalysis{}, ErrInsufficientData
	}
	raw, err := buildUnwrappedTimeline(frames)
	if err != nil {
		return TrackingAnalysis{}, err
	}
	bins := resampleTrackingBins(raw)
	if len(bins) < minTrackingBins {
		return TrackingAnalysis{}, ErrInsufficientData
	}
	return summarizeTrackingBins(bins), nil
}

func buildUnwrappedTimeline(frames []TrackingFrame) ([]trackingSample, error) {
	out := make([]trackingSample, len(frames))
	var elapsed float64
	for i, f := range frames {
		if !validTrackingFrame(f) {
			return nil, ErrInvalidInput
		}
		if i > 0 {
			elapsed += float64(f.DTUs)
		}
		ty, ay := f.TargetYawDeg, f.AimYawDeg
		if i > 0 {
			ty = out[i-1].targetYaw + shortestAngleDelta(f.TargetYawDeg, out[i-1].targetYaw)
			ay = out[i-1].aimYaw + shortestAngleDelta(f.AimYawDeg, out[i-1].aimYaw)
		}
		out[i] = trackingSample{
			timeUs:      elapsed,
			targetYaw:   ty,
			targetPitch: f.TargetPitchDeg,
			aimYaw:      ay,
			aimPitch:    f.AimPitchDeg,
			radius:      f.TargetRadiusDeg,
		}
	}
	return out, nil
}

func validTrackingFrame(f TrackingFrame) bool {
	if !isFinite(f.TargetYawDeg) || !isFinite(f.TargetPitchDeg) {
		return false
	}
	if !isFinite(f.AimYawDeg) || !isFinite(f.AimPitchDeg) {
		return false
	}
	return isFinite(f.TargetRadiusDeg) && f.TargetRadiusDeg >= 0
}

func resampleTrackingBins(raw []trackingSample) []trackingSample {
	totalUs := raw[len(raw)-1].timeUs
	binCount := int(math.Floor(totalUs/trackingBinUs)) + 1
	if totalUs < (minTrackingBins-1)*trackingBinUs || binCount < minTrackingBins {
		return nil
	}
	bins := make([]trackingSample, binCount)
	cursor := 0
	for i := 0; i < binCount; i++ {
		targetT := float64(i) * trackingBinUs
		for cursor < len(raw)-2 && raw[cursor+1].timeUs < targetT {
			cursor++
		}
		bins[i] = interpolateSample(raw[cursor], raw[cursor+1], targetT)
	}
	return bins
}

func interpolateSample(a, b trackingSample, t float64) trackingSample {
	span := b.timeUs - a.timeUs
	alpha := 0.0
	if span > 0 {
		alpha = clampFloat((t-a.timeUs)/span, 0, 1)
	}
	return trackingSample{
		timeUs:      t,
		targetYaw:   a.targetYaw + (b.targetYaw-a.targetYaw)*alpha,
		targetPitch: a.targetPitch + (b.targetPitch-a.targetPitch)*alpha,
		aimYaw:      a.aimYaw + (b.aimYaw-a.aimYaw)*alpha,
		aimPitch:    a.aimPitch + (b.aimPitch-a.aimPitch)*alpha,
		radius:      a.radius + (b.radius-a.radius)*alpha,
	}
}

func summarizeTrackingBins(bins []trackingSample) TrackingAnalysis {
	hits := 0
	var sumErr, sumLag float64
	movingCount := 0
	for i, b := range bins {
		errDeg := math.Hypot(b.aimYaw-b.targetYaw, b.aimPitch-b.targetPitch)
		sumErr += errDeg
		if errDeg <= b.radius {
			hits++
		}
		if i > 0 {
			if lag, ok := computeSignedLag(bins[i-1], b); ok {
				sumLag += lag
				movingCount++
			}
		}
	}
	n := float64(len(bins))
	lagBias := 0.0
	if movingCount > 0 {
		lagBias = sumLag / float64(movingCount)
	}
	jitter := computeJitterEnergy(bins)
	delta := suggestTrackingScaleDelta(lagBias, jitter)
	return TrackingAnalysis{
		TimeOnTargetPct:     roundTo(float64(hits)/n*100.0, 2),
		MeanAngularErrorDeg: roundTo(sumErr/n, 3),
		LagBiasDeg:          roundTo(lagBias, 3),
		JitterEnergy:        roundTo(jitter, 4),
		EffectiveBinHz:      trackingBinHz,
		SuggestedScaleDelta: roundTo(delta, 4),
	}
}

func computeSignedLag(prev, curr trackingSample) (float64, bool) {
	vy := curr.targetYaw - prev.targetYaw
	vp := curr.targetPitch - prev.targetPitch
	speed := math.Hypot(vy, vp)
	if speed <= minTargetSpeedDegBin {
		return 0, false
	}
	lagY := curr.targetYaw - curr.aimYaw
	lagP := curr.targetPitch - curr.aimPitch
	return (lagY*vy + lagP*vp) / speed, true
}

func computeJitterEnergy(bins []trackingSample) float64 {
	if len(bins) < 4 {
		return 0
	}
	vy := make([]float64, len(bins)-1)
	vp := make([]float64, len(bins)-1)
	for i := 1; i < len(bins); i++ {
		vy[i-1] = bins[i].aimYaw - bins[i-1].aimYaw
		vp[i-1] = bins[i].aimPitch - bins[i-1].aimPitch
	}
	var sumSq float64
	count := len(vy) - 2
	for i := 0; i < count; i++ {
		d2y := vy[i+2] - 2.0*vy[i+1] + vy[i]
		d2p := vp[i+2] - 2.0*vp[i+1] + vp[i]
		sumSq += d2y*d2y + d2p*d2p
	}
	return sumSq / float64(count)
}

func suggestTrackingScaleDelta(lagBias, jitter float64) float64 {
	lagTerm := clampFloat(lagBias*lagDeltaGain, -maxScaleDelta, maxScaleDelta)
	jitterPenalty := 0.0
	if jitter > jitterPenaltyStart {
		jitterPenalty = clampFloat((jitter-jitterPenaltyStart)*jitterPenaltyGain, 0, maxJitterPenalty)
	}
	return clampFloat(lagTerm-jitterPenalty, -maxScaleDelta, maxScaleDelta)
}

func shortestAngleDelta(nextDeg, prevDeg float64) float64 {
	d := math.Mod(nextDeg-prevDeg+180.0, 360.0)
	if d < 0 {
		d += 360.0
	}
	return d - 180.0
}
