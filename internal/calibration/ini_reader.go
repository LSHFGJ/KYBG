package calibration

import (
	"bufio"
	"io"
	"math"
	"os"
	"regexp"
	"strconv"
	"strings"
)

var (
	iniNamePattern = regexp.MustCompile(`MouseSensitiveName="([^"]+)"`)
	iniSensPattern = regexp.MustCompile(`MouseSensitivity=([-+]?\d*\.?\d+)`)
)

var iniScopeMapping = map[string]ScopeType{
	"normal":    ScopeGeneral,
	"targeting": ScopeTargeting,
	"scoping":   ScopeIronRedDot,
	"scope2x":   Scope2x,
	"scope3x":   Scope3x,
	"scope4x":   Scope4x,
	"scope6x":   Scope6x,
	"scope8x":   Scope8x,
	"scope15x":  Scope15x,
}

// INISensitivitySnapshot holds parsed read-only values from GameUserSettings.ini.
type INISensitivitySnapshot struct {
	Profile     PUBGSensitivityProfile
	Present     map[ScopeType]bool
	HasVertical bool
}

// SensitivityDiffRow represents one row in the Current vs Recommended diff table.
type SensitivityDiffRow struct {
	Field       string
	Current     float64
	Recommended float64
	Delta       float64
	HasCurrent  bool
}

// ReadGameUserSettingsFile strictly reads and parses a local GameUserSettings.ini file.
func ReadGameUserSettingsFile(path string) (INISensitivitySnapshot, error) {
	if strings.TrimSpace(path) == "" {
		return INISensitivitySnapshot{}, ErrInvalidInput
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return INISensitivitySnapshot{}, err
	}
	return ParseGameUserSettings(strings.NewReader(string(data)))
}

// ParseGameUserSettings strictly reads INI text and extracts PUBG sensitivity fields.
func ParseGameUserSettings(r io.Reader) (INISensitivitySnapshot, error) {
	if r == nil {
		return INISensitivitySnapshot{}, ErrInvalidInput
	}
	snap := INISensitivitySnapshot{
		Profile: PUBGSensitivityProfile{VerticalMultiplier: 1.0},
		Present: make(map[ScopeType]bool, len(iniScopeMapping)),
	}
	scanner := bufio.NewScanner(r)
	for scanner.Scan() {
		parseINILine(strings.TrimSpace(scanner.Text()), &snap)
	}
	if err := scanner.Err(); err != nil {
		return INISensitivitySnapshot{}, err
	}
	return snap, nil
}

// CompareProfiles builds a Current vs Recommended diff table from parsed INI
// values and a calibrated PUBGSensitivityProfile.
func CompareProfiles(current INISensitivitySnapshot, recommended PUBGSensitivityProfile) []SensitivityDiffRow {
	rows := []SensitivityDiffRow{
		diffRow(string(ScopeGeneral), current.Profile.General, recommended.General, current.Present[ScopeGeneral]),
		diffRow(string(ScopeTargeting), current.Profile.Targeting, recommended.Targeting, current.Present[ScopeTargeting]),
		diffRow(string(ScopeIronRedDot), current.Profile.IronRedDot, recommended.IronRedDot, current.Present[ScopeIronRedDot]),
		diffRow(string(Scope2x), current.Profile.Scope2x, recommended.Scope2x, current.Present[Scope2x]),
		diffRow(string(Scope3x), current.Profile.Scope3x, recommended.Scope3x, current.Present[Scope3x]),
		diffRow(string(Scope4x), current.Profile.Scope4x, recommended.Scope4x, current.Present[Scope4x]),
		diffRow(string(Scope6x), current.Profile.Scope6x, recommended.Scope6x, current.Present[Scope6x]),
		diffRow(string(Scope8x), current.Profile.Scope8x, recommended.Scope8x, current.Present[Scope8x]),
		diffRow(string(Scope15x), current.Profile.Scope15x, recommended.Scope15x, current.Present[Scope15x]),
		diffRow("VerticalMultiplier", current.Profile.VerticalMultiplier, recommended.VerticalMultiplier, current.HasVertical),
	}
	return rows
}

func parseINILine(line string, snap *INISensitivitySnapshot) {
	if line == "" || strings.HasPrefix(line, ";") || strings.HasPrefix(line, "#") || strings.HasPrefix(line, "[") {
		return
	}
	if strings.HasPrefix(line, "MouseSensitiveList=") {
		parseMouseSensitiveEntry(line, snap)
		return
	}
	if val, ok := parseVerticalLine(line); ok {
		snap.Profile.VerticalMultiplier = math.Round(val*100) / 100
		snap.HasVertical = true
	}
}

func parseMouseSensitiveEntry(line string, snap *INISensitivitySnapshot) {
	nameMatch := iniNamePattern.FindStringSubmatch(line)
	sensMatch := iniSensPattern.FindStringSubmatch(line)
	if len(nameMatch) < 2 || len(sensMatch) < 2 {
		return
	}
	scope, ok := iniScopeMapping[strings.ToLower(strings.TrimSpace(nameMatch[1]))]
	if !ok {
		return
	}
	val, err := strconv.ParseFloat(sensMatch[1], 64)
	if err != nil || math.IsNaN(val) || math.IsInf(val, 0) {
		return
	}
	assignScopeValue(&snap.Profile, scope, math.Round(val*10)/10)
	snap.Present[scope] = true
}

func parseVerticalLine(line string) (float64, bool) {
	idx := strings.IndexByte(line, '=')
	if idx <= 0 {
		return 0, false
	}
	key := strings.TrimSpace(line[:idx])
	if key != "VerticalSensitivityMultiplier" && key != "MouseVerticalSensitivityMultiplier" {
		return 0, false
	}
	val, err := strconv.ParseFloat(strings.TrimSpace(line[idx+1:]), 64)
	if err != nil || !isPositiveFinite(val) {
		return 0, false
	}
	return val, true
}

func assignScopeValue(p *PUBGSensitivityProfile, scope ScopeType, val float64) {
	targets := map[ScopeType]*float64{
		ScopeGeneral:    &p.General,
		ScopeTargeting:  &p.Targeting,
		ScopeIronRedDot: &p.IronRedDot,
		Scope2x:         &p.Scope2x,
		Scope3x:         &p.Scope3x,
		Scope4x:         &p.Scope4x,
		Scope6x:         &p.Scope6x,
		Scope8x:         &p.Scope8x,
		Scope15x:        &p.Scope15x,
	}
	if ptr, ok := targets[scope]; ok {
		*ptr = val
	}
}

func diffRow(field string, current, recommended float64, hasCurrent bool) SensitivityDiffRow {
	delta := 0.0
	if hasCurrent {
		delta = math.Round((recommended-current)*100) / 100
	}
	return SensitivityDiffRow{
		Field:       field,
		Current:     current,
		Recommended: recommended,
		Delta:       delta,
		HasCurrent:  hasCurrent,
	}
}
