package calibration

import (
	"fmt"
	"math"
)

// Point2D holds a viewport coordinate in pixels.
type Point2D struct{ X, Y float64 }

// GridLine represents a projected range floor reference line.
type GridLine struct {
	X1, Y1, X2, Y2, DistanceM float64
	Major                     bool
}

// TargetSilhouette holds projected geometry and hit state for one 3D target.
type TargetSilhouette struct {
	ID                                        int
	DistanceM, HitFlash, Health, HeadRadiusPx float64
	Visible                                   bool
	HeadCenter                                Point2D
	TorsoQuad                                 [4]Point2D
}

// RangeHUD summarizes live telemetry rendered over the 3D range viewport.
type RangeHUD struct {
	ActiveCmPer360, ActiveHFOVDeg, ActiveVerticalMult float64
	LastOvershootDeg, TimeOnTargetPct                 float64
	Scope                                             ScopeType
	Strategy                                          ScopeStrategy
	Drill                                             DrillKind
	TrialCount, HitCount, RecoilTierIndex             int
	DPICounts                                         int64
	StatusText                                        string
	Bracket                                           *ComfortBracket
	Tracking                                          *TrackingAnalysis
	Recoil                                            *RecoilComparison
	DPI                                               *DPITestResult
}

// RangeScene contains projected geometry and HUD telemetry for one frame.
type RangeScene struct {
	ViewW, ViewH, HorizonY, ScopeVignette float64
	GridLines                             []GridLine
	Targets                               []TargetSilhouette
	ReticleOffset                         Point2D
	HUD                                   RangeHUD
}

func (r *Range3D) handleTriggerPull() bool {
	hitIdx, errDeg := r.findHitTarget()
	if hitIdx >= 0 {
		r.hitCount, r.targets[hitIdx].hitFlash = r.hitCount+1, 1.0
	}
	r.lastOvershoot = errDeg
	if r.cfg.Drill == DrillFlickStaircase && r.staircase != nil {
		t := r.targets[0]
		dist := math.Max(1.0, math.Abs(shortestAngleDelta(math.Atan2(t.x, t.z)*rangeRadToDeg, t.fromYaw)))
		width := math.Atan2(r.cfg.Spec.Movement.TorsoWidthM, t.z) * rangeRadToDeg
		metrics := FlickTrialMetrics{
			TargetDistDeg: dist, TargetWidthDeg: width, FirstStopErrDeg: errDeg,
			SettleMs: math.Max(120.0, r.trialElapsedMs), Hit: hitIdx >= 0,
		}
		if _, err := r.staircase.RecordTrial(metrics); err == nil {
			b := r.staircase.Bracket()
			r.lastBracket, r.trialCount, r.trialElapsedMs = &b, r.trialCount+1, 0
			r.targets[0].x, r.targets[0].fromYaw = -t.x, r.yawDeg
			r.SetBaseCmPer360(r.staircase.CurrentCmPer360())
		}
	}
	return hitIdx >= 0
}

func (r *Range3D) recordTrackSample(dtUs uint64) {
	t, mv := r.targets[0], r.cfg.Spec.Movement
	r.trackFrames = append(r.trackFrames, TrackingFrame{
		TargetYawDeg:    math.Atan2(t.x, t.z) * rangeRadToDeg,
		TargetPitchDeg:  math.Atan2(mv.StandHeightM*0.5-eyeHeightM, t.z) * rangeRadToDeg,
		AimYawDeg:       r.yawDeg,
		AimPitchDeg:     r.pitchDeg,
		TargetRadiusDeg: math.Atan2(mv.TorsoWidthM*0.6, t.z) * rangeRadToDeg,
		DTUs:            dtUs,
	})
	if res, err := AnalyzeTracking(r.trackFrames); err == nil {
		r.lastTracking = &res
	}
}

// Step advances moving targets, hit flashes, recoil burst cadence, and recovery.
func (r *Range3D) Step(dtSec float64) {
	if !isPositiveFinite(dtSec) {
		return
	}
	decay := math.Exp(-recoilRecoverHz * dtSec)
	r.trialElapsedMs += dtSec * 1000.0
	r.kickYaw, r.kickPitch = r.kickYaw*decay, r.kickPitch*decay
	for i := range r.targets {
		r.targets[i].hitFlash = math.Max(0, r.targets[i].hitFlash-dtSec*4.0)
		r.targets[i].x += r.targets[i].vx * dtSec
		if r.targets[i].vx != 0 && math.Abs(r.targets[i].x) > 12.0 {
			r.targets[i].vx = -r.targets[i].vx
		}
	}
	if r.cfg.Drill == DrillRecoilBurst && r.prevLeftDown && r.recoilIdx < len(r.recoilPattern) {
		r.stepRecoilBurst(dtSec * 1000.0)
	}
}

func (r *Range3D) stepRecoilBurst(dtMs float64) {
	r.recoilTimerMs += dtMs
	step := r.recoilPattern[r.recoilIdx]
	if r.recoilTimerMs < step.DelayMs && r.recoilIdx > 0 {
		return
	}
	r.recoilTimerMs = 0
	r.pitchDeg = clampFloat(r.pitchDeg+step.PitchKickDeg, -maxPitchDeg, maxPitchDeg)
	r.yawDeg = wrapAngleDeg(r.yawDeg + step.YawKickDeg)
	r.kickPitch += step.PitchKickDeg * 0.25
	r.kickYaw += step.YawKickDeg * 0.25
	r.recoilVertErr = append(r.recoilVertErr, r.pitchDeg)
	r.recoilHorizErr = append(r.recoilHorizErr, r.yawDeg)
	r.recoilIdx++
	if r.recoilIdx >= len(r.recoilPattern) {
		r.finalizeRecoilTier()
	}
}

func (r *Range3D) finalizeRecoilTier() {
	tiers := r.cfg.Spec.VerticalTiers
	mult := r.cfg.VerticalMultiplier
	if len(tiers) > 0 && r.recoilTierIdx < len(tiers) {
		mult = tiers[r.recoilTierIdx]
	}
	r.recoilTrials = append(r.recoilTrials, RecoilTrialInput{
		WeaponID: r.cfg.WeaponID, Scope: r.cfg.Scope, Multiplier: mult,
		EffectiveDPI: r.cfg.EffectiveDPI, VerticalSamplesDeg: r.recoilVertErr,
		HorizontalSamplesDeg: r.recoilHorizErr, TotalPullCm: r.recoilPullCm,
	})
	if comp, err := EvaluateRecoilTiers(r.recoilTrials); err == nil {
		r.lastRecoil = &comp
	}
	r.recoilTierIdx++
	r.trialCount++
	r.recoilIdx, r.recoilTimerMs, r.recoilPullCm = 0, 0, 0
	r.recoilVertErr, r.recoilHorizErr = nil, nil
	r.yawDeg, r.pitchDeg, r.prevLeftDown = 0, 0, false
	if len(tiers) > 0 && r.recoilTierIdx < len(tiers) {
		next := tiers[r.recoilTierIdx]
		r.SetVerticalMultiplier(next)
		r.statusText = fmt.Sprintf("Tier %d/%d done - next %.2fx (hold LMB)", r.recoilTierIdx, len(tiers), next)
	} else if r.lastRecoil != nil {
		r.statusText = fmt.Sprintf("Recoil test complete - best %.2fx", r.lastRecoil.RecommendedMultiplier)
	}
}

// ProjectPoint projects a world point (+Z forward, +X right, +Y up) onto screen pixels.
func (r *Range3D) ProjectPoint(wx, wy, wz, viewW, viewH float64) (float64, float64, float64, bool) {
	if viewW <= 0 || viewH <= 0 {
		return 0, 0, 0, false
	}
	yaw, pitch := (r.yawDeg+r.kickYaw)*rangeDegToRad, (r.pitchDeg+r.kickPitch)*rangeDegToRad
	sy, cy, sp, cp := math.Sin(yaw), math.Cos(yaw), math.Sin(pitch), math.Cos(pitch)
	dx, dy, dz := wx, wy-eyeHeightM, wz
	cz := dx*sy*cp + dy*sp + dz*cy*cp
	if cz <= minProjDepthM {
		return 0, 0, cz, false
	}
	focal := (viewW * 0.5) / math.Tan(r.activeHFOV*rangeDegToRad*0.5)
	return viewW*0.5 + ((dx*cy-dz*sy)/cz)*focal, viewH*0.5 - ((-dx*sy*sp+dy*cp-dz*cy*sp)/cz)*focal, cz, true
}

// BuildScene constructs the projected 2D drawing primitives and live HUD metrics.
func (r *Range3D) BuildScene(viewW, viewH float64) RangeScene {
	focal, tot := (viewW*0.5)/math.Tan(r.activeHFOV*rangeDegToRad*0.5), 0.0
	if r.lastTracking != nil {
		tot = r.lastTracking.TimeOnTargetPct
	}
	return RangeScene{
		ViewW: viewW, ViewH: viewH,
		HorizonY:      viewH*0.5 + math.Tan((r.pitchDeg+r.kickPitch)*rangeDegToRad)*focal,
		GridLines:     r.buildGridLines(viewW, viewH),
		Targets:       r.buildTargets(viewW, viewH, focal),
		ReticleOffset: Point2D{X: r.kickYaw * focal * rangeDegToRad, Y: -r.kickPitch * focal * rangeDegToRad},
		ScopeVignette: roundTo(clampFloat((r.cfg.PlayerFOV-r.activeHFOV)/r.cfg.PlayerFOV, 0, 0.85), 3),
		HUD: RangeHUD{
			ActiveCmPer360: roundTo(r.activeCmPer360, 2), ActiveHFOVDeg: roundTo(r.activeHFOV, 2),
			ActiveVerticalMult: roundTo(r.cfg.VerticalMultiplier, 2),
			Scope:              r.cfg.Scope, Strategy: r.cfg.Strategy, Drill: r.cfg.Drill,
			TrialCount: r.trialCount, HitCount: r.hitCount, DPICounts: r.dpiSession.TotalCounts(),
			LastOvershootDeg: roundTo(r.lastOvershoot, 2), TimeOnTargetPct: tot,
			RecoilTierIndex: r.recoilTierIdx, StatusText: r.statusText,
			Bracket: r.lastBracket, Tracking: r.lastTracking, Recoil: r.lastRecoil, DPI: r.lastDPI,
		},
	}
}

func (r *Range3D) buildGridLines(viewW, viewH float64) []GridLine {
	lines := make([]GridLine, 0, 10)
	for _, z := range []float64{15, 30, 50, 100, 200} {
		x1, y1, _, ok1 := r.ProjectPoint(-20, 0, z, viewW, viewH)
		x2, y2, _, ok2 := r.ProjectPoint(20, 0, z, viewW, viewH)
		if ok1 && ok2 {
			lines = append(lines, GridLine{X1: x1, Y1: y1, X2: x2, Y2: y2, DistanceM: z, Major: z == 50 || z == 100})
		}
	}
	for _, laneX := range []float64{-12, -6, 0, 6, 12} {
		x1, y1, _, ok1 := r.ProjectPoint(laneX, 0, 8, viewW, viewH)
		x2, y2, _, ok2 := r.ProjectPoint(laneX, 0, 200, viewW, viewH)
		if ok1 && ok2 {
			lines = append(lines, GridLine{X1: x1, Y1: y1, X2: x2, Y2: y2, DistanceM: 0, Major: laneX == 0})
		}
	}
	return lines
}

func (r *Range3D) buildTargets(viewW, viewH, focal float64) []TargetSilhouette {
	mv, out := r.cfg.Spec.Movement, make([]TargetSilhouette, 0, len(r.targets))
	headY := mv.StandHeightM - mv.HeadRadiusM
	topY := mv.StandHeightM - mv.HeadRadiusM*2
	botY := topY - mv.TorsoHeightM
	hw := mv.TorsoWidthM * 0.5
	for _, t := range r.targets {
		hx, hy, d, ok := r.ProjectPoint(t.x, headY, t.z, viewW, viewH)
		if !ok {
			out = append(out, TargetSilhouette{ID: t.id, DistanceM: t.z})
			continue
		}
		p0x, p0y, _, _ := r.ProjectPoint(t.x-hw, topY, t.z, viewW, viewH)
		p1x, p1y, _, _ := r.ProjectPoint(t.x+hw, topY, t.z, viewW, viewH)
		p2x, p2y, _, _ := r.ProjectPoint(t.x+hw, botY, t.z, viewW, viewH)
		p3x, p3y, _, _ := r.ProjectPoint(t.x-hw, botY, t.z, viewW, viewH)
		out = append(out, TargetSilhouette{
			ID: t.id, DistanceM: t.z, Visible: true, HitFlash: t.hitFlash, Health: t.health,
			HeadCenter: Point2D{X: hx, Y: hy}, HeadRadiusPx: (mv.HeadRadiusM / d) * focal,
			TorsoQuad: [4]Point2D{{p0x, p0y}, {p1x, p1y}, {p2x, p2y}, {p3x, p3y}},
		})
	}
	return out
}

func (r *Range3D) findHitTarget() (int, float64) {
	mv, aimYaw, aimPitch, bestErr := r.cfg.Spec.Movement, r.yawDeg+r.kickYaw, r.pitchDeg+r.kickPitch, 999.0
	for i, t := range r.targets {
		ty, sign := math.Atan2(t.x, t.z)*rangeRadToDeg, 1.0
		if shortestAngleDelta(ty, t.fromYaw) < 0 {
			sign = -1.0
		}
		errDeg := shortestAngleDelta(aimYaw, ty) * sign
		if math.Abs(errDeg) < math.Abs(bestErr) {
			bestErr = errDeg
		}
		botP := math.Atan2(mv.StandHeightM-mv.HeadRadiusM*2-mv.TorsoHeightM-eyeHeightM, t.z) * rangeRadToDeg
		topP := math.Atan2(mv.StandHeightM-eyeHeightM, t.z) * rangeRadToDeg
		if math.Abs(errDeg) <= math.Atan2(mv.TorsoWidthM*0.5, t.z)*rangeRadToDeg && aimPitch >= botP && aimPitch <= topP {
			return i, errDeg
		}
	}
	return -1, bestErr
}

func wrapAngleDeg(deg float64) float64 {
	w := math.Mod(deg+180.0, 360.0)
	if w < 0 {
		w += 360.0
	}
	return w - 180.0
}
