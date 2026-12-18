package calibration

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const samplePUBGINI = `
[/Script/TslGame.TslGameUserSettings]
; Comment line should be ignored
MouseSensitiveList=(MouseSensitiveName="Normal",MouseSensitivity=48.500000,LastConvertedMouseSensitivity=0.018669)
MouseSensitiveList=(MouseSensitiveName="Targeting",MouseSensitivity=48.500000,LastConvertedMouseSensitivity=0.018669)
MouseSensitiveList=(MouseSensitiveName="Scoping",MouseSensitivity=46.000000,LastConvertedMouseSensitivity=0.016641)
MouseSensitiveList=(MouseSensitiveName="Scope2X",MouseSensitivity=45.000000,LastConvertedMouseSensitivity=0.015897)
MouseSensitiveList=(MouseSensitiveName="Scope4X",MouseSensitivity=42.000000,LastConvertedMouseSensitivity=0.013845)
MouseSensitiveList=(MouseSensitiveName="Scope8X",MouseSensitivity=39.500000,LastConvertedMouseSensitivity=0.012340)
VerticalSensitivityMultiplier=1.150000
`

func TestParseGameUserSettings(t *testing.T) {
	snap, err := ParseGameUserSettings(strings.NewReader(samplePUBGINI))
	if err != nil {
		t.Fatalf("parse failed: %v", err)
	}
	if snap.Profile.General != 48.5 || snap.Profile.Scope8x != 39.5 {
		t.Fatalf("unexpected parsed sensitivities: %+v", snap.Profile)
	}
	if !snap.HasVertical || snap.Profile.VerticalMultiplier != 1.15 || snap.Present[Scope15x] {
		t.Fatalf("unexpected vertical or scope15x presence: %+v", snap)
	}
}

func TestCompareProfilesDiff(t *testing.T) {
	snap, err := ParseGameUserSettings(strings.NewReader(samplePUBGINI))
	if err != nil {
		t.Fatalf("parse failed: %v", err)
	}
	recommended := PUBGSensitivityProfile{General: 50.0, Scope8x: 45.0, Scope15x: 45.0, VerticalMultiplier: 1.05}
	diff := CompareProfiles(snap, recommended)
	if len(diff) != 10 {
		t.Fatalf("expected 10 diff rows, got %d", len(diff))
	}
	assertDiffRow(t, diff[0], "General", 1.5, true)
	assertDiffRow(t, diff[8], "Scope15x", 0, false)
	assertDiffRow(t, diff[9], "VerticalMultiplier", -0.1, true)
}

func assertDiffRow(t *testing.T, row SensitivityDiffRow, field string, delta float64, hasCurrent bool) {
	t.Helper()
	if row.Field != field || row.Delta != delta || row.HasCurrent != hasCurrent {
		t.Fatalf("unexpected diff row %s: got %+v", field, row)
	}
}

func TestReadGameUserSettingsFile(t *testing.T) {
	path := filepath.Join(t.TempDir(), "GameUserSettings.ini")
	if err := os.WriteFile(path, []byte(samplePUBGINI), 0600); err != nil {
		t.Fatal(err)
	}
	snap, err := ReadGameUserSettingsFile(path)
	if err != nil {
		t.Fatalf("ReadGameUserSettingsFile failed: %v", err)
	}
	if snap.Profile.IronRedDot != 46.0 || snap.Profile.Scope4x != 42.0 {
		t.Fatalf("unexpected parsed file values: %+v", snap.Profile)
	}
}
