//go:build windows

package desktop

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"

	"github.com/LSHFGJ/KYBG/internal/calibration"
	"github.com/LSHFGJ/KYBG/internal/calibration/rawinput"
	"github.com/egoist/mygo"
	"github.com/egoist/mygo/ui"
)

const (
	calTabAudit = iota
	calTabRange
)

var (
	calStrategies      = []calibration.ScopeStrategy{calibration.StrategyProHybrid, calibration.StrategyMDV0, calibration.StrategyNativeUniform}
	calStrategyLabels  = []string{"PUBG Pro Hybrid", "MDV 0% Focal", "Native Uniform"}
	calRoles           = []calibration.RolePreference{calibration.RoleEntry, calibration.RoleBalanced, calibration.RoleSniper}
	calRoleLabels      = []string{"Entry", "Balanced", "Sniper"}
	calDrills          = []calibration.DrillKind{calibration.DrillFreePractice, calibration.DrillDPIRuler, calibration.DrillFlickStaircase, calibration.DrillTrackingStrafe, calibration.DrillRecoilBurst}
	calDrillLabels     = []string{"Free", "10cm DPI", "Flick Staircase", "Tracking", "Recoil Burst"}
	calScopes          = []calibration.ScopeType{calibration.ScopeGeneral, calibration.ScopeIronRedDot, calibration.Scope2x, calibration.Scope3x, calibration.Scope4x, calibration.Scope6x, calibration.Scope8x}
	calScopeLabels     = []string{"Hip", "1x", "2x", "3x", "4x", "6x", "8x"}
	calWeapons         = []string{"beryl", "aug", "hk416", "mini14"}
	calWeaponLabels    = []string{"Beryl M762", "AUG A3", "M416", "Mini14"}
	calTrackSpeeds     = []string{"sprint", "vehicle"}
	calTrackLabels     = []string{"Sprint 6.0m/s", "Vehicle 25m/s"}
	calCrosshairSVG    = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><line x1="22" x2="18" y1="12" y2="12"/><line x1="6" x2="2" y1="12" y2="12"/><line x1="12" x2="12" y1="6" y2="2"/><line x1="12" x2="12" y1="22" y2="18"/></svg>`))
	calDefaultSpecPath = filepath.Join(".local", "calibration_assets", "pubg_spec.json")
)

type calibrationLab struct {
	spec        calibration.PUBGSpec
	guard       *calibration.Guard
	sysAudit    calibration.SystemMouseAudit
	iniSnap     calibration.INISnapshot
	iniLoaded   bool
	iniPath     string
	iniErr      string
	lastDPI     *calibration.DPITestResult
	win         *mygo.Window
	closed      atomic.Bool
	stopSafety  chan struct{}
	stopOnce    sync.Once
	mu          sync.Mutex
	range3d     *calibration.Range3D
	rawCtrl     *rawinput.Controller
	pending     []calibration.RawSample
	scene       calibration.RangeScene
	sigTab      *ui.Signal[int]
	sigNomDPI   *ui.Signal[float64]
	sigMeasDPI  *ui.Signal[float64]
	sigFOV      *ui.Signal[float64]
	sigBaseCm   *ui.Signal[float64]
	sigVertMult *ui.Signal[float64]
	sigStrategy *ui.Signal[int]
	sigRole     *ui.Signal[int]
	sigDrill    *ui.Signal[int]
	sigScope    *ui.Signal[int]
	sigWeapon   *ui.Signal[int]
	sigSpeed    *ui.Signal[int]
	sigLocked   *ui.Signal[bool]
	sigBlocked  *ui.Signal[bool]
	sigStatus   *ui.Signal[string]
	sigRev      *ui.Signal[uint64]
}

func newCalibrationLab() *calibrationLab {
	spec := loadCalibrationSpec()
	lab := &calibrationLab{
		spec:        spec,
		guard:       calibration.NewGuard(calibration.NewSystemProcessDetector()),
		stopSafety:  make(chan struct{}),
		sigTab:      ui.NewSignal(calTabAudit),
		sigNomDPI:   ui.NewSignal(800.0),
		sigMeasDPI:  ui.NewSignal(800.0),
		sigFOV:      ui.NewSignal(95.0),
		sigBaseCm:   ui.NewSignal(35.0),
		sigVertMult: ui.NewSignal(1.00),
		sigStrategy: ui.NewSignal(0),
		sigRole:     ui.NewSignal(1),
		sigDrill:    ui.NewSignal(0),
		sigScope:    ui.NewSignal(0),
		sigWeapon:   ui.NewSignal(0),
		sigSpeed:    ui.NewSignal(0),
		sigLocked:   ui.NewSignal(false),
		sigBlocked:  ui.NewSignal(false),
		sigStatus:   ui.NewSignal("Ready - offline calibration only"),
		sigRev:      ui.NewSignal(uint64(1)),
	}
	lab.rescanSystemAndINI()
	lab.initRange3D()
	return lab
}

func loadCalibrationSpec() calibration.PUBGSpec {
	for _, p := range calibrationSpecCandidates() {
		if p == "" {
			continue
		}
		if _, err := os.Stat(p); err == nil {
			if spec, loadErr := calibration.LoadPUBGSpecFile(p); loadErr == nil {
				return spec
			}
		}
	}
	return calibration.DefaultPUBGSpec()
}

func calibrationSpecCandidates() []string {
	out := []string{os.Getenv("KYBG_CALIBRATION_SPEC"), calDefaultSpecPath}
	if exe, err := os.Executable(); err == nil {
		dir := filepath.Dir(exe)
		out = append(out,
			filepath.Join(dir, "pubg_spec.json"),
			filepath.Join(dir, "..", calDefaultSpecPath),
		)
	}
	return out
}

func (l *calibrationLab) bump() {
	l.sigRev.Set(l.sigRev.Peek() + 1)
}

func (l *calibrationLab) refreshSafety() bool {
	blocked := l.guard.EnsureSafe() != nil
	if blocked && l.sigLocked.Peek() {
		l.unlockRawInput("game_detected")
	}
	if l.sigBlocked.Peek() != blocked {
		l.sigBlocked.Set(blocked)
	}
	return !blocked
}

func (l *calibrationLab) rescanSystemAndINI() {
	l.sysAudit = calibration.InspectSystemMouse()
	l.iniPath = l.sysAudit.DefaultINIPath
	l.iniLoaded, l.iniErr = false, ""
	if l.sysAudit.INIExists && l.iniPath != "" {
		snap, err := calibration.ReadGameUserSettingsFile(l.iniPath)
		if err != nil {
			l.iniErr = err.Error()
		} else {
			l.iniSnap, l.iniLoaded = snap, true
			l.seedSignalsFromINI(snap)
		}
	}
	_ = l.refreshSafety()
	l.bump()
}

func (l *calibrationLab) seedSignalsFromINI(snap calibration.INISnapshot) {
	if snap.HasFPPFOV && inRange(snap.FPPFOV, calibration.MinFOVDeg, calibration.MaxFOVDeg) {
		l.sigFOV.Set(snap.FPPFOV)
	}
	if snap.HasVertical && inRange(snap.VerticalMultiplier, calibration.MinVerticalMultiplier, calibration.MaxVerticalMultiplier) {
		l.sigVertMult.Set(snap.VerticalMultiplier)
	}
	l.seedBaseCmFromINI(snap)
}

func (l *calibrationLab) seedBaseCmFromINI(snap calibration.INISnapshot) {
	slot, ok := snap.Slots[calibration.ScopeGeneral]
	if !ok || slot.Slider <= 0 {
		return
	}
	cm, err := calibration.SliderToCmPer360(l.spec, slot.Slider, l.sigMeasDPI.Peek(), l.sigFOV.Peek())
	if err == nil && inRange(cm, 10, 100) {
		l.sigBaseCm.Set(float64(int(cm*10+0.5)) / 10.0)
	}
}

func inRange(v, lo, hi float64) bool {
	return v >= lo && v <= hi
}

func (l *calibrationLab) initRange3D() {
	r, err := calibration.NewRange3D(calibration.RangeConfig{
		Spec:                l.spec,
		PlayerFOV:           l.sigFOV.Peek(),
		EffectiveDPI:        l.sigMeasDPI.Peek(),
		BaseCmPer360:        l.sigBaseCm.Peek(),
		VerticalMultiplier:  l.sigVertMult.Peek(),
		Scope:               calScopes[l.sigScope.Peek()],
		Strategy:            calStrategies[l.sigStrategy.Peek()],
		WeaponID:            calWeapons[l.sigWeapon.Peek()],
		TrackingTargetSpeed: calTrackSpeeds[l.sigSpeed.Peek()],
		Drill:               calDrills[l.sigDrill.Peek()],
		Role:                calRoles[l.sigRole.Peek()],
	})
	if err != nil {
		return
	}
	l.mu.Lock()
	l.range3d = r
	l.mu.Unlock()
}

func (l *calibrationLab) syncRangeParams() {
	l.mu.Lock()
	r := l.range3d
	if r != nil {
		_ = r.SetPlayerFOV(l.sigFOV.Peek())
		r.SetEffectiveDPI(l.sigMeasDPI.Peek())
		r.SetBaseCmPer360(l.sigBaseCm.Peek())
		r.SetVerticalMultiplier(l.sigVertMult.Peek())
		_ = r.SetStrategy(calStrategies[l.sigStrategy.Peek()])
		_ = r.SetScope(calScopes[l.sigScope.Peek()])
		_ = r.SetWeapon(calWeapons[l.sigWeapon.Peek()])
		r.SetTrackingTargetSpeed(calTrackSpeeds[l.sigSpeed.Peek()])
	}
	l.mu.Unlock()
}

func (l *calibrationLab) currentInput() calibration.CalibrationInput {
	w, h := 1920, 1080
	if l.iniSnap.ScreenWidth > 0 && l.iniSnap.ScreenHeight > 0 {
		w, h = l.iniSnap.ScreenWidth, l.iniSnap.ScreenHeight
	}
	return calibration.CalibrationInput{
		NominalDPI:   l.sigNomDPI.Peek(),
		MeasuredDPI:  l.sigMeasDPI.Peek(),
		ScreenWidth:  w,
		ScreenHeight: h,
		FOV:          l.sigFOV.Peek(),
	}
}

func (l *calibrationLab) currentProfile() (calibration.PUBGSensitivityProfile, error) {
	return calibration.BuildProfile(l.spec, l.currentInput(), calibration.ProfileOptions{
		BaseCmPer360:       l.sigBaseCm.Peek(),
		VerticalMultiplier: l.sigVertMult.Peek(),
		Strategy:           calStrategies[l.sigStrategy.Peek()],
	})
}

func (l *calibrationLab) auditFindings() []calibration.AuditFinding {
	return calibration.AuditSetup(l.iniSnap, l.sysAudit, l.lastDPI)
}

func (l *calibrationLab) applyRangeResults() {
	l.mu.Lock()
	hud := l.scene.HUD
	l.mu.Unlock()
	applied := make([]string, 0, 3)
	if hud.DPI != nil {
		l.lastDPI = hud.DPI
		l.sigMeasDPI.Set(hud.DPI.MeasuredDPI)
		applied = append(applied, fmt.Sprintf("DPI %.0f", hud.DPI.MeasuredDPI))
	}
	if hud.Bracket != nil && hud.Bracket.TrialsCompleted > 0 {
		l.sigBaseCm.Set(hud.Bracket.RecommendedCmPer360)
		applied = append(applied, fmt.Sprintf("%.1f cm/360", hud.Bracket.RecommendedCmPer360))
	}
	if hud.Recoil != nil && len(hud.Recoil.Tiers) > 0 {
		l.sigVertMult.Set(hud.Recoil.RecommendedMultiplier)
		applied = append(applied, fmt.Sprintf("Vert %.2fx", hud.Recoil.RecommendedMultiplier))
	}
	if len(applied) == 0 {
		l.sigStatus.Set("Run a 3D drill first to generate results")
		return
	}
	l.sigStatus.Set("Applied to converter: " + strings.Join(applied, ", "))
	l.syncRangeParams()
	l.bump()
}

func (l *calibrationLab) formatClipboardSummary() string {
	prof, err := l.currentProfile()
	if err != nil {
		return ""
	}
	var b strings.Builder
	fmt.Fprintf(&b, "KYBG Calibration Profile (%s | FOV %.0f | DPI %.0f | %.1f cm/360 | Vert %.2fx)\n",
		prof.Strategy, prof.FPPFOV, prof.EffectiveDPI, prof.BaseCmPer360, prof.VerticalMultiplier)
	for _, sc := range calibration.AllScopes {
		slot := prof.Slots[sc]
		fmt.Fprintf(&b, "%-11s Slider=%5.1f  LastConverted=%.6f  HFOV=%5.2f  cm/360=%6.1f\n",
			slot.Scope, slot.Slider, slot.LastConverted, slot.HFOVDeg, slot.CmPer360)
	}
	return b.String()
}
