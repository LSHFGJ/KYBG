package calibration

import "math"

// CurveKey mirrors an Unreal Engine FRichCurveKey keyframe.
type CurveKey struct {
	Time          float64 `json:"time"`
	Value         float64 `json:"value"`
	ArriveTangent float64 `json:"arrive_tangent,omitempty"`
	LeaveTangent  float64 `json:"leave_tangent,omitempty"`
	Linear        bool    `json:"linear,omitempty"`
}

// EvalRichCurve evaluates an Unreal Engine FRichCurve (cubic Hermite or linear)
// at parameter t, matching UE4's clamping and duplicate-time key behavior.
func EvalRichCurve(keys []CurveKey, t float64) float64 {
	n := len(keys)
	if n == 0 {
		return 0
	}
	if n == 1 || t <= keys[0].Time {
		return keys[0].Value
	}
	if t >= keys[n-1].Time {
		return keys[n-1].Value
	}
	idx := findCurveSegment(keys, t)
	k0, k1 := keys[idx], keys[idx+1]
	dt := k1.Time - k0.Time
	if dt <= 0 {
		return k1.Value
	}
	alpha := (t - k0.Time) / dt
	if k0.Linear {
		return k0.Value + (k1.Value-k0.Value)*alpha
	}
	a2 := alpha * alpha
	a3 := a2 * alpha
	h00 := 2*a3 - 3*a2 + 1
	h10 := a3 - 2*a2 + alpha
	h01 := -2*a3 + 3*a2
	h11 := a3 - a2
	return h00*k0.Value + h10*k0.LeaveTangent*dt + h01*k1.Value + h11*k1.ArriveTangent*dt
}

func findCurveSegment(keys []CurveKey, t float64) int {
	for i := 0; i < len(keys)-1; i++ {
		if keys[i].Time <= t && t < keys[i+1].Time {
			return i
		}
	}
	return len(keys) - 2
}

// InvertRichCurve solves EvalRichCurve(keys, t) == target over [minT, maxT]
// for a monotonically non-decreasing curve using binary search.
func InvertRichCurve(keys []CurveKey, target, minT, maxT float64) float64 {
	lo, hi := minT, maxT
	vLo := EvalRichCurve(keys, lo)
	if target <= vLo {
		return lo
	}
	vHi := EvalRichCurve(keys, hi)
	if target >= vHi {
		return hi
	}
	for i := 0; i < 60; i++ {
		mid := 0.5 * (lo + hi)
		vMid := EvalRichCurve(keys, mid)
		if math.Abs(vMid-target) <= 1e-13 {
			return mid
		}
		if vMid < target {
			lo = mid
		} else {
			hi = mid
		}
	}
	return 0.5 * (lo + hi)
}

// defaultMouseSensitivityCurve returns the exact 2026-12 PUBG MouseSensitiveCurve
// UE4 CurveFloat keyframes (including its real T=80 duplicate key).
func defaultMouseSensitivityCurve() []CurveKey {
	return []CurveKey{
		{Time: 0.0, Value: 0.002, ArriveTangent: 0.0, LeaveTangent: 0.0},
		{Time: 10.0, Value: 0.003169786, ArriveTangent: 0.00015118864, LeaveTangent: 0.00015118864},
		{Time: 20.0, Value: 0.005023773, ArriveTangent: 0.00023963218, LeaveTangent: 0.00023963218},
		{Time: 30.0, Value: 0.00796243, ArriveTangent: 0.00037976872, LeaveTangent: 0.00037976872},
		{Time: 40.0, Value: 0.012619147, ArriveTangent: 0.0006018785, LeaveTangent: 0.0006018785},
		{Time: 50.0, Value: 0.02, ArriveTangent: 0.0009539359, LeaveTangent: 0.0009539359},
		{Time: 60.0, Value: 0.031697866, ArriveTangent: 0.0015118865, LeaveTangent: 0.0015118865},
		{Time: 70.0, Value: 0.05023773, ArriveTangent: 0.002375824, LeaveTangent: 0.002375824},
		{Time: 80.0, Value: 0.07921434, ArriveTangent: 0.00293947, LeaveTangent: 0.00293947},
		{Time: 80.0, Value: 0.07963243, ArriveTangent: 0.00469771, LeaveTangent: 0.00469771},
		{Time: 90.0, Value: 0.12619147, ArriveTangent: 0.00601838, LeaveTangent: 0.00601838},
		{Time: 100.0, Value: 0.2, ArriveTangent: 0.00953936, LeaveTangent: 0.00953936},
		{Time: 110.0, Value: 0.31697863, ArriveTangent: 0.01511886, LeaveTangent: 0.01511886},
		{Time: 120.0, Value: 0.5023773, Linear: true},
	}
}

type weaponCurveBundle struct {
	horiz, vert, extra []CurveKey
}

func defaultWeaponRecoilCurves() map[string]weaponCurveBundle {
	return map[string]weaponCurveBundle{
		"beryl":  berylRecoilCurves(),
		"aug":    augRecoilCurves(),
		"hk416":  hk416RecoilCurves(),
		"mini14": mini14RecoilCurves(),
	}
}

func berylRecoilCurves() weaponCurveBundle {
	return weaponCurveBundle{
		horiz: []CurveKey{
			{Time: 0.0, Value: 0.16, ArriveTangent: 0.04232387, LeaveTangent: 0.04232387},
			{Time: 0.8, Value: 0.19, ArriveTangent: 0.0246, LeaveTangent: 0.0246},
			{Time: 2.1, Value: 0.32, ArriveTangent: 0.0698, LeaveTangent: 0.0698},
			{Time: 3.1, Value: 0.36, ArriveTangent: 0.0785, LeaveTangent: 0.0785},
		},
		vert: []CurveKey{
			{Time: 0.0, Value: 0.60, ArriveTangent: 0.609, LeaveTangent: 0.609},
			{Time: 0.5, Value: 0.90, ArriveTangent: 0.1631, LeaveTangent: 0.1631},
			{Time: 1.6, Value: 1.05, ArriveTangent: 0.2183, LeaveTangent: 0.2183},
			{Time: 2.6, Value: 1.20, ArriveTangent: 0.2709, LeaveTangent: 0.2709},
			{Time: 3.1, Value: 1.35, ArriveTangent: 0.5506, LeaveTangent: 0.5506},
		},
		extra: []CurveKey{
			{Time: 0.0, Value: 0.0},
			{Time: 3.5, Value: 1.5, Linear: true},
		},
	}
}

func augRecoilCurves() weaponCurveBundle {
	return weaponCurveBundle{
		horiz: []CurveKey{
			{Time: 0.0, Value: 0.0884, ArriveTangent: 0.0137, LeaveTangent: 0.0137},
			{Time: 0.5, Value: 0.1206, ArriveTangent: 0.1226, LeaveTangent: 0.1226},
			{Time: 2.43, Value: 0.3078, ArriveTangent: 0.0605, LeaveTangent: 0.0605},
		},
		vert: []CurveKey{
			{Time: 0.0, Value: 0.415, ArriveTangent: 0.6678, LeaveTangent: 0.0},
			{Time: 1.5, Value: 0.896, ArriveTangent: 0.2653, LeaveTangent: 0.2653},
			{Time: 2.88, Value: 1.179, ArriveTangent: 0.3746, LeaveTangent: 0.3746},
			{Time: 3.3, Value: 1.268},
		},
		extra: []CurveKey{
			{Time: 0.0, Value: 0.0},
			{Time: 3.5, Value: 1.5, Linear: true},
		},
	}
}

func hk416RecoilCurves() weaponCurveBundle {
	return weaponCurveBundle{
		horiz: []CurveKey{
			{Time: 0.0, Value: 0.095, ArriveTangent: 0.1268, LeaveTangent: 0.1268},
			{Time: 0.5, Value: 0.152, ArriveTangent: 0.1162, LeaveTangent: 0.1163},
			{Time: 2.3, Value: 0.3515, ArriveTangent: 0.3071, LeaveTangent: 0.3071},
		},
		vert: []CurveKey{
			{Time: 0.0, Value: 0.36, ArriveTangent: 0.4694, LeaveTangent: 0.4694},
			{Time: 1.4, Value: 0.80, ArriveTangent: 0.2205, LeaveTangent: 0.2205},
			{Time: 3.0810688, Value: 1.0392307, ArriveTangent: 0.043, LeaveTangent: 0.043},
			{Time: 3.30368, Value: 1.1420268, ArriveTangent: 0.5828, LeaveTangent: 0.5828},
		},
		extra: []CurveKey{
			{Time: 1.5, Value: 0.0, ArriveTangent: 0.79, LeaveTangent: 0.0},
			{Time: 3.5, Value: 0.5, Linear: true},
		},
	}
}

func mini14RecoilCurves() weaponCurveBundle {
	return weaponCurveBundle{
		horiz: []CurveKey{
			{Time: 0.0, Value: 0.0315, ArriveTangent: 0.054742426, LeaveTangent: 0.054742124},
			{Time: 0.375, Value: 0.045, ArriveTangent: 0.119733445, LeaveTangent: 0.11973263},
			{Time: 0.8, Value: 0.315, ArriveTangent: 0.26167908, LeaveTangent: 0.26167616},
			{Time: 1.5, Value: 0.35, Linear: true},
		},
		vert: []CurveKey{
			{Time: 0.0, Value: 0.35, ArriveTangent: 0.673217, LeaveTangent: 0.6732152},
			{Time: 0.5, Value: 0.45, ArriveTangent: 0.32907644, LeaveTangent: 0.3290762},
			{Time: 1.0, Value: 0.80, ArriveTangent: 1.3161007, LeaveTangent: 1.3161023},
			{Time: 2.2, Value: 1.50, ArriveTangent: 0.0, LeaveTangent: 0.12638389},
		},
		extra: []CurveKey{
			{Time: 0.0, Value: 0.0},
			{Time: 3.5, Value: 1.5, Linear: true},
		},
	}
}
