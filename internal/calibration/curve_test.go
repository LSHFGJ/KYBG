package calibration

import (
	"math"
	"testing"
)

func TestMouseSensitivityCurveExactUE4(t *testing.T) {
	spec := DefaultPUBGSpec()
	// Exact unpacked UE4 MouseSensitiveCurve values (including T=5 cubic bend and T=75/T=80 quirk).
	cases := []struct {
		slider float64
		wantLC float64
		tol    float64
	}{
		{0, 0.00200000, 1e-8},
		{5, 0.00239591, 1e-6},
		{50, 0.02000000, 1e-8},
		{75, 0.06402148, 1e-6},
		{80, 0.07963243, 1e-7},
		{100, 0.20000000, 1e-8},
	}
	for _, tc := range cases {
		lc, err := SliderToLC(spec, tc.slider)
		if err != nil {
			t.Fatalf("SliderToLC(%v) error: %v", tc.slider, err)
		}
		if math.Abs(lc-tc.wantLC) > tc.tol {
			t.Fatalf("SliderToLC(%v) = %.8f, want %.8f", tc.slider, lc, tc.wantLC)
		}
		back, err := LCToSlider(spec, lc)
		if err != nil {
			t.Fatalf("LCToSlider(%v) error: %v", lc, err)
		}
		if math.Abs(back-tc.slider) > 1e-4 {
			t.Fatalf("round-trip slider(%v -> %v -> %v) drift too large", tc.slider, lc, back)
		}
	}
}

func TestRecoilCurvesEvaluation(t *testing.T) {
	spec := DefaultPUBGSpec()
	for _, id := range []string{"beryl", "aug", "hk416", "mini14"} {
		w, ok := spec.Weapons[id]
		if !ok {
			t.Fatalf("missing weapon %s", id)
		}
		v0 := EvalRichCurve(w.RecoilCurveVert, 0.0)
		vMid := EvalRichCurve(w.RecoilCurveVert, 1.5)
		vHigh := EvalRichCurve(w.RecoilCurveVert, 3.5)
		if !(v0 > 0 && vMid > v0 && vHigh >= vMid) {
			t.Fatalf("%s vertical curve must climb monotonically: %.3f -> %.3f -> %.3f", id, v0, vMid, vHigh)
		}
		h0 := EvalRichCurve(w.RecoilCurveHoriz, 0.0)
		hHigh := EvalRichCurve(w.RecoilCurveHoriz, 3.5)
		if !(h0 > 0 && hHigh > h0) {
			t.Fatalf("%s horizontal curve must grow under sustained fire: %.4f -> %.4f", id, h0, hHigh)
		}
	}
}
