package calibration

import (
	"fmt"
	"math"
)

const (
	defaultXORSeed       uint64  = 0x9e3779b97f4a7c15
	recoilHorizWeight            = 0.85
	recoilPullLimitCm            = 14.0
	recoilPullPenaltyPer         = 0.25
	defaultShotDelayMs           = 100.0
	mantissa53Float      float64 = float64(uint64(1) << 53)
)

// RecoilStep defines the deterministic recoil kick for a single shot index.
type RecoilStep struct {
	ShotIndex    int
	PitchKickDeg float64
	YawKickDeg   float64
	DelayMs      float64
}

// RecoilTrialInput contains recorded error samples for one vertical multiplier tier.
type RecoilTrialInput struct {
	WeaponID             string
	Scope                ScopeType
	Multiplier           float64
	EffectiveDPI         float64
	VerticalSamplesDeg   []float64
	HorizontalSamplesDeg []float64
	TotalPullCm          float64
}

// GenerateBurstPattern builds a deterministic burst recoil sequence using xorshift64.
func GenerateBurstPattern(weapon WeaponRecoilSpec, crouched bool, seed uint64) []RecoilStep {
	rounds := weapon.DefaultBurstRounds
	if rounds <= 0 {
		return nil
	}
	delayMs := defaultShotDelayMs
	if isPositiveFinite(weapon.RPM) {
		delayMs = 60000.0 / weapon.RPM
	}
	crouchMult := positiveOrOne(weapon.CrouchRecoilMultiplier)
	if !crouched {
		crouchMult = 1.0
	}
	attVert := positiveOrOne(weapon.AttachmentVertMult)
	attHoriz := positiveOrOne(weapon.AttachmentHorizMult)
	rng := seed
	if rng == 0 {
		rng = defaultXORSeed
	}
	steps := make([]RecoilStep, rounds)
	recoilVal, dirSign := 0.0, 1.0
	dtSec := delayMs / 1000.0
	for i := 0; i < rounds; i++ {
		rng = xorshift64(rng)
		mag := float64(rng>>11) / mantissa53Float
		rng2 := xorshift64(rng)
		varUnit := float64(rng2>>11)/mantissa53Float*2.0 - 1.0
		dirSign = nextHorizontalDir(weapon, i, rng, dirSign)
		pitchKick, horizAmp := sampleShotRecoil(weapon, i, recoilVal, varUnit)
		steps[i] = RecoilStep{
			ShotIndex:    i,
			PitchKickDeg: pitchKick * crouchMult * attVert,
			YawKickDeg:   horizontalKickFromAmp(weapon, horizAmp, mag, dirSign) * crouchMult * attHoriz,
			DelayMs:      delayMs,
		}
		recoilVal = advanceRecoilValue(weapon, recoilVal, dtSec)
	}
	return steps
}

func sampleShotRecoil(w WeaponRecoilSpec, shot int, recoilVal, varUnit float64) (float64, float64) {
	if len(w.RecoilCurveVert) > 0 {
		vert := EvalRichCurve(w.RecoilCurveVert, recoilVal)
		if w.VerticalRecoilVariation > 0 {
			vert *= 1.0 + varUnit*w.VerticalRecoilVariation
		}
		horiz := w.HorizontalMaxDeg
		if len(w.RecoilCurveHoriz) > 0 {
			horiz = EvalRichCurve(w.RecoilCurveHoriz, recoilVal)
		}
		return vert, horiz
	}
	vertMult := 1.0 + w.ClimbAccelPerShot*float64(shot)
	if shot == 0 {
		vertMult = w.FirstShotVertMult
	}
	return w.VerticalKickDeg * recoilSpeedScale(w) * vertMult, w.HorizontalMaxDeg
}

func advanceRecoilValue(w WeaponRecoilSpec, current, dtSec float64) float64 {
	climb := w.RecoilValueClimb
	if climb <= 0 {
		climb = 0.65
	}
	next := current + climb - w.RecoilValueFall*dtSec
	maxVal := w.VerticalRecoilMax
	if maxVal <= 0 {
		maxVal = 8.0
	}
	return clampFloat(next, 0, maxVal)
}

func recoilSpeedScale(w WeaponRecoilSpec) float64 {
	if !isPositiveFinite(w.RecoilSpeedVertical) {
		return 1.0
	}
	return clampFloat(w.RecoilSpeedVertical/12.0, 0.75, 1.50)
}

func nextHorizontalDir(w WeaponRecoilSpec, shot int, rng uint64, cur float64) float64 {
	switchEvery := w.BulletsPerSwitch
	if switchEvery <= 0 {
		switchEvery = 1
	}
	if shot%switchEvery != 0 {
		return cur
	}
	bias := clampFloat(0.5+w.HorizontalTendency*0.5, 0.15, 0.85)
	roll := float64((rng>>20)&0xFFFF) / 65535.0
	if roll < bias {
		return 1.0
	}
	return -1.0
}

func horizontalKickFromAmp(w WeaponRecoilSpec, amp, mag, dirSign float64) float64 {
	minScalar := clampFloat(w.HorizontalMinScalar, 0.0, 0.95)
	scaled := minScalar + (1.0-minScalar)*mag
	return dirSign * scaled * amp
}

// EvaluateRecoilTiers scores candidate vertical multiplier tiers and recommends the best.
func EvaluateRecoilTiers(trials []RecoilTrialInput) (RecoilComparison, error) {
	if len(trials) == 0 {
		return RecoilComparison{}, ErrInsufficientData
	}
	results := make([]RecoilTierResult, len(trials))
	bestIdx := 0
	for i, t := range trials {
		res, err := scoreRecoilTier(t)
		if err != nil {
			return RecoilComparison{}, err
		}
		results[i] = res
		if isBetterRecoilTier(res, results[bestIdx]) {
			bestIdx = i
		}
	}
	best := results[bestIdx]
	summary := fmt.Sprintf(
		"Recommended vertical multiplier %.2fx for %s (%s): vertical RMSE %.2f deg, horizontal drift %.2f deg, pull %.1f cm.",
		best.Multiplier, best.WeaponID, best.Scope, best.VerticalRMSEDeg, best.HorizontalDriftDeg, best.TotalPullDistanceCm,
	)
	return RecoilComparison{
		WeaponID:              best.WeaponID,
		Scope:                 best.Scope,
		Tiers:                 results,
		RecommendedMultiplier: best.Multiplier,
		Summary:               summary,
	}, nil
}

func scoreRecoilTier(t RecoilTrialInput) (RecoilTierResult, error) {
	if err := validateRecoilTrial(t); err != nil {
		return RecoilTierResult{}, err
	}
	vertRMSE, err := sliceRMS(t.VerticalSamplesDeg)
	if err != nil {
		return RecoilTierResult{}, err
	}
	horizDrift := 0.0
	if len(t.HorizontalSamplesDeg) > 0 {
		if horizDrift, err = sliceRMS(t.HorizontalSamplesDeg); err != nil {
			return RecoilTierResult{}, err
		}
	}
	pullPenalty := math.Max(0, t.TotalPullCm-recoilPullLimitCm) * recoilPullPenaltyPer
	score := vertRMSE + recoilHorizWeight*horizDrift + pullPenalty
	return RecoilTierResult{
		Multiplier:          roundTo(t.Multiplier, 3),
		WeaponID:            t.WeaponID,
		Scope:               t.Scope,
		VerticalRMSEDeg:     roundTo(vertRMSE, 3),
		HorizontalDriftDeg:  roundTo(horizDrift, 3),
		TotalPullDistanceCm: roundTo(t.TotalPullCm, 2),
		Score:               roundTo(score, 3),
	}, nil
}

func validateRecoilTrial(t RecoilTrialInput) error {
	if !isPositiveFinite(t.Multiplier) || !isPositiveFinite(t.EffectiveDPI) {
		return ErrInvalidInput
	}
	if len(t.VerticalSamplesDeg) == 0 {
		return ErrInsufficientData
	}
	if !isFinite(t.TotalPullCm) || t.TotalPullCm < 0 {
		return ErrInvalidInput
	}
	return nil
}

func isBetterRecoilTier(cand, best RecoilTierResult) bool {
	if cand.Score != best.Score {
		return cand.Score < best.Score
	}
	return math.Abs(cand.Multiplier-1.0) < math.Abs(best.Multiplier-1.0)
}

func sliceRMS(vals []float64) (float64, error) {
	var sumSq float64
	for _, v := range vals {
		if !isFinite(v) {
			return 0, ErrInvalidInput
		}
		sumSq += v * v
	}
	return math.Sqrt(sumSq / float64(len(vals))), nil
}

func xorshift64(x uint64) uint64 {
	x ^= x << 13
	x ^= x >> 7
	x ^= x << 17
	return x
}

func positiveOrOne(v float64) float64 {
	if isPositiveFinite(v) {
		return v
	}
	return 1.0
}
