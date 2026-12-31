//go:build windows

package desktop

import (
	"strings"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/calibration"
	"github.com/egoist/mygo/ui"
)

func TestCalibrationLabSummaryAndTelemetry(t *testing.T) {
	lab := &calibrationLab{
		spec:        calibration.DefaultPUBGSpec(),
		sigNomDPI:   ui.NewSignal(800.0),
		sigMeasDPI:  ui.NewSignal(800.0),
		sigFOV:      ui.NewSignal(103.0),
		sigBaseCm:   ui.NewSignal(35.0),
		sigVertMult: ui.NewSignal(1.10),
		sigStrategy: ui.NewSignal(0),
		sigRole:     ui.NewSignal(1),
		sigDrill:    ui.NewSignal(0),
		sigScope:    ui.NewSignal(0),
		sigWeapon:   ui.NewSignal(0),
		sigSpeed:    ui.NewSignal(0),
		sigStatus:   ui.NewSignal(""),
		sigRev:      ui.NewSignal(uint64(1)),
	}
	summary := lab.formatClipboardSummary()
	if !strings.Contains(summary, "LastConverted=") || !strings.Contains(summary, "Scope8x") {
		t.Fatalf("unexpected clipboard summary: %s", summary)
	}
	lab.seedSignalsFromINI(calibration.INISnapshot{
		FPPFOV:             90,
		HasFPPFOV:          true,
		VerticalMultiplier: 1.15,
		HasVertical:        true,
		Slots:              map[calibration.ScopeType]calibration.ScopeSlotValue{calibration.ScopeGeneral: {Scope: calibration.ScopeGeneral, Slider: 40}},
	})
	if lab.sigFOV.Peek() != 90 || lab.sigVertMult.Peek() != 1.15 {
		t.Fatalf("expected INI seed FOV=90 vert=1.15, got %v / %v", lab.sigFOV.Peek(), lab.sigVertMult.Peek())
	}
	msg := formatRangeTelemetrySummary(calibration.RangeHUD{
		Bracket: &calibration.ComfortBracket{LowCmPer360: 32, HighCmPer360: 38, RecommendedCmPer360: 35, TrialsCompleted: 4},
	})
	if !strings.Contains(msg, "32.0-38.0 cm/360") {
		t.Fatalf("unexpected telemetry summary: %s", msg)
	}
}
