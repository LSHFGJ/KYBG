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

func TestParseGameUserSettingsAndDiff(t *testing.T) {
	snap, err := ParseGameUserSettings(strings.NewReader(samplePUBGINI))
	if err != nil {
		t.Fatalf("parse failed: %v", err)
	}
	if snap.Profile.General != 48.5 || snap.Profile.Scope8x != 39.5 {
		t.Fatalf("unexpected parsed sensitivities: %+v", snap.Profile)
	}
	if !snap.HasVertical || snap.Profile.VerticalMultiplier != 1.15 {
		t.Fatalf("unexpected vertical multiplier: %+v", snap.Profile)
	}
	if snap.Present[Scope15x] {
		t.Fatal("expected Scope15x to be absent")
	}

	recommended := PUBGSensitivityProfile{
		General:            50.0,
		Scope8x:            45.0,
		Scope15x:           45.0,
		VerticalMultiplier: 1.05,
	}
	diff := CompareProfiles(snap, recommended)
	if len(diff) != 10 {
		t.Fatalf("expected 10 diff rows, got %d", len(diff))
	}
	if diff[0].Field != "General" || diff[0].Delta != 1.5 || !diff[0].HasCurrent {
		t.Fatalf("unexpected General diff row: %+v", diff[0])
	}
	if diff[8].Field != "Scope15x" || diff[8].HasCurrent || diff[8].Delta != 0 {
		t.Fatalf("unexpected absent Scope15x diff row: %+v", diff[8])
	}
	if diff[9].Field != "VerticalMultiplier" || diff[9].Delta != -0.1 {
		t.Fatalf("unexpected VerticalMultiplier diff row: %+v", diff[9])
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
