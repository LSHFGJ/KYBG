package calibration

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestParseGameUserSettingsSingleLineAndKeys(t *testing.T) {
	ini := strings.Join([]string{
		"[/Script/TslGame.TslGameUserSettings]",
		"ResolutionSizeX=2560",
		"ResolutionSizeY=1440",
		"FpsCameraFov=103.000000",
		"VerticalSensitivityMultiplier=1.100000",
		`MouseSensitiveList=((MouseSensitiveName="Normal",MouseSensitivity=48.0,LastConvertedMouseSensitivity=0.0182),(MouseSensitiveName="Targeting",MouseSensitivity=45.0,LastConvertedMouseSensitivity=0.0159),(MouseSensitiveName="Scoping",MouseSensitivity=42.0,LastConvertedMouseSensitivity=0.0138),(MouseSensitiveName="Scope2X",MouseSensitivity=40.0,LastConvertedMouseSensitivity=0.0126),(MouseSensitiveName="Scope3X",MouseSensitivity=38.0,LastConvertedMouseSensitivity=0.0115),(MouseSensitiveName="Scope4X",MouseSensitivity=36.0,LastConvertedMouseSensitivity=0.0105),(MouseSensitiveName="Scope6X",MouseSensitivity=34.0,LastConvertedMouseSensitivity=0.0096),(MouseSensitiveName="Scope8X",MouseSensitivity=32.0,LastConvertedMouseSensitivity=0.0087),(MouseSensitiveName="Scope15X",MouseSensitivity=30.0,LastConvertedMouseSensitivity=0.0079))`,
		`CustomInputSettins=(ActionKeyList=((ActionName="Aim",Keys=((Key=RightMouseButton),())),(ActionName="ADS",Keys=((Key=RightMouseButton),()))))`,
	}, "\n")

	snap, err := ParseGameUserSettings(strings.NewReader(ini))
	if err != nil {
		t.Fatalf("ParseGameUserSettings error: %v", err)
	}
	if len(snap.Slots) != 9 {
		t.Fatalf("expected 9 parsed slots, got %d", len(snap.Slots))
	}
	assertSingleLineINISlots(t, snap)
	assertSingleLineINIMeta(t, snap)
}

func assertSingleLineINISlots(t *testing.T, snap INISnapshot) {
	t.Helper()
	if snap.Slots[ScopeGeneral].Slider != 48.0 || snap.Slots[ScopeGeneral].LastConverted != 0.0182 {
		t.Fatalf("unexpected General slot: %+v", snap.Slots[ScopeGeneral])
	}
	if snap.Slots[ScopeIronRedDot].Slider != 42.0 || snap.Slots[Scope15x].Slider != 30.0 {
		t.Fatalf("unexpected scope values: %+v / %+v", snap.Slots[ScopeIronRedDot], snap.Slots[Scope15x])
	}
}

func assertSingleLineINIMeta(t *testing.T, snap INISnapshot) {
	t.Helper()
	if !snap.HasFPPFOV || snap.FPPFOV != 103.0 {
		t.Fatalf("unexpected FOV: %v (has=%v)", snap.FPPFOV, snap.HasFPPFOV)
	}
	if !snap.HasVertical || snap.VerticalMultiplier != 1.1 {
		t.Fatalf("unexpected vertical multiplier: %v (has=%v)", snap.VerticalMultiplier, snap.HasVertical)
	}
	if snap.ScreenWidth != 2560 || snap.ScreenHeight != 1440 {
		t.Fatalf("unexpected resolution: %dx%d", snap.ScreenWidth, snap.ScreenHeight)
	}
	if !snap.HasKeyCheck || !snap.SameAimADSKey {
		t.Fatalf("expected SameAimADSKey=true with HasKeyCheck=true, got %v/%v", snap.SameAimADSKey, snap.HasKeyCheck)
	}
}

func TestParseGameUserSettingsMultiLineAndFile(t *testing.T) {
	ini := strings.Join([]string{
		"MouseVerticalSensitivityMultiplier=1.05",
		"FpsCameraFov=90",
		"MouseSensitiveList=(",
		`  (SensitiveName="normal",Sensitivity=50.5,LastConvertedMouseSensitivity=0.0205),`,
		`  (SensitiveName="scope4x",Sensitivity=37.0,LastConvertedMouseSensitivity=0.0110)`,
		")",
		`CustomInputSettins=(ActionKeyList=((ActionName="Aim",Keys=((Key=LeftControl))),(ActionName="ToggleADS",Keys=((Key=RightMouseButton)))))`,
	}, "\n")
	path := filepath.Join(t.TempDir(), "GameUserSettings.ini")
	if err := os.WriteFile(path, []byte(ini), 0o600); err != nil {
		t.Fatalf("write temp ini: %v", err)
	}
	snap, err := ReadGameUserSettingsFile(path)
	if err != nil {
		t.Fatalf("ReadGameUserSettingsFile error: %v", err)
	}
	if snap.Slots[ScopeGeneral].Slider != 50.5 || snap.Slots[Scope4x].Slider != 37.0 {
		t.Fatalf("unexpected multi-line slots: %+v", snap.Slots)
	}
	if !snap.HasKeyCheck || snap.SameAimADSKey {
		t.Fatalf("expected separated Aim/ADS keys, got has=%v same=%v", snap.HasKeyCheck, snap.SameAimADSKey)
	}
}

func TestCompareProfilesAndAuditSetup(t *testing.T) {
	spec := DefaultPUBGSpec()
	input := CalibrationInput{NominalDPI: 800, MeasuredDPI: 800, ScreenWidth: 1920, ScreenHeight: 1080, FOV: 103}
	profile, err := BuildProfile(spec, input, ProfileOptions{BaseCmPer360: 35, Strategy: StrategyMDV0})
	if err != nil {
		t.Fatalf("BuildProfile error: %v", err)
	}
	snap := INISnapshot{
		Slots:              map[ScopeType]ScopeSlotValue{ScopeGeneral: {Scope: ScopeGeneral, Slider: 50.0}},
		FPPFOV:             80.0,
		HasFPPFOV:          true,
		VerticalMultiplier: 1.40,
		HasVertical:        true,
		SameAimADSKey:      true,
		HasKeyCheck:        true,
	}
	diffs := CompareProfiles(snap, profile)
	if len(diffs) != len(AllScopes) {
		t.Fatalf("expected %d diff rows, got %d", len(AllScopes), len(diffs))
	}
	if !diffs[0].HasCurrent || diffs[1].HasCurrent {
		t.Fatalf("expected HasCurrent true only on General slot")
	}

	sys := SystemMouseAudit{Supported: true, EnhancePointerPrecision: true, PointerSpeed: 12}
	dpi := &DPITestResult{NominalDPI: 800, MeasuredDPI: 860, DeviationPct: 7.5}
	findings := AuditSetup(snap, sys, dpi)
	severities := make(map[string]AuditSeverity, len(findings))
	for _, f := range findings {
		severities[f.Code] = f.Severity
	}
	want := map[string]AuditSeverity{
		"windows_epp":           AuditError,
		"windows_pointer_speed": AuditWarning,
		"fpp_fov":               AuditWarning,
		"vertical_multiplier":   AuditWarning,
		"aim_ads_key":           AuditWarning,
		"dpi_deviation":         AuditWarning,
	}
	for code, sev := range want {
		if severities[code] != sev {
			t.Fatalf("finding %s severity=%q, want %q", code, severities[code], sev)
		}
	}
}
