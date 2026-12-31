package calibration

import (
	"bufio"
	"fmt"
	"io"
	"math"
	"os"
	"regexp"
	"strconv"
	"strings"
)

const (
	iniMaxScanBytes                 = 4 * 1024 * 1024
	minWarnFOVDeg                   = 85.0
	minOKFOVDeg, maxOKFOVDeg        = 90.0, 103.0
	minOKVert, maxOKVert            = 1.00, 1.25
	maxDPIDeviation, targetWinSpeed = 5.0, 10
)

var (
	reParenEntry    = regexp.MustCompile(`\(([^()]+)\)`)
	reSensName      = regexp.MustCompile(`(?i)(?:Mouse)?SensitiveName\s*=\s*"?([A-Za-z0-9]+)"?`)
	reSensSlider    = regexp.MustCompile(`(?i)(?:^|[,(\s])(?:Mouse)?Sensitivity\s*=\s*([-+]?[0-9]*\.?[0-9]+)`)
	reSensLC        = regexp.MustCompile(`(?i)LastConvertedMouseSensitivity\s*=\s*([-+]?[0-9]*\.?[0-9]+(?:[eE][-+]?[0-9]+)?)`)
	reActionName    = regexp.MustCompile(`(?i)ActionName\s*=\s*"([^"]+)"`)
	scopeNameLookup = map[string]ScopeType{
		"normal": ScopeGeneral, "targeting": ScopeTargeting, "scoping": ScopeIronRedDot,
		"scope2x": Scope2x, "scope3x": Scope3x, "scope4x": Scope4x,
		"scope6x": Scope6x, "scope8x": Scope8x, "scope15x": Scope15x,
	}
)

// INISnapshot holds parsed values extracted from PUBG GameUserSettings.ini.
type INISnapshot struct {
	Slots              map[ScopeType]ScopeSlotValue
	FPPFOV             float64
	HasFPPFOV          bool
	VerticalMultiplier float64
	HasVertical        bool
	ScreenWidth        int
	ScreenHeight       int
	SameAimADSKey      bool
	HasKeyCheck        bool
}

// SensitivityDiffRow compares a current INI slot value against a recommended profile slot.
type SensitivityDiffRow struct {
	Scope             ScopeType
	Field             string
	CurrentSlider     float64
	RecommendedSlider float64
	RecommendedLC     float64
	Delta             float64
	HasCurrent        bool
}

// ReadGameUserSettingsFile opens and parses a PUBG GameUserSettings.ini file.
func ReadGameUserSettingsFile(path string) (INISnapshot, error) {
	f, err := os.Open(path)
	if err != nil {
		return INISnapshot{}, err
	}
	defer func() { _ = f.Close() }()
	return ParseGameUserSettings(f)
}

// ParseGameUserSettings parses PUBG single-line nested and multi-line INI formats.
func ParseGameUserSettings(r io.Reader) (INISnapshot, error) {
	snap := INISnapshot{Slots: make(map[ScopeType]ScopeSlotValue)}
	state := &iniParseState{}
	sc := bufio.NewScanner(r)
	sc.Buffer(make([]byte, 64*1024), iniMaxScanBytes)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line != "" && line[0] != ';' && line[0] != '[' {
			state.processLine(line, &snap)
		}
	}
	if err := sc.Err(); err != nil {
		return INISnapshot{}, err
	}
	finalizeKeyCheck(state.customInput.String(), &snap)
	return snap, nil
}

type iniParseState struct {
	sensDepth   int
	inputDepth  int
	customInput strings.Builder
}

func (p *iniParseState) processLine(line string, snap *INISnapshot) {
	lower := strings.ToLower(line)
	if p.sensDepth > 0 || strings.HasPrefix(lower, "mousesensitivelist=") {
		parseSensEntries(line, snap.Slots)
		p.sensDepth += strings.Count(line, "(") - strings.Count(line, ")")
		return
	}
	if p.inputDepth > 0 || strings.HasPrefix(lower, "custominputsettins=") || strings.HasPrefix(lower, "custominputsettings=") {
		p.customInput.WriteByte(' ')
		p.customInput.WriteString(line)
		p.inputDepth += strings.Count(line, "(") - strings.Count(line, ")")
		return
	}
	parseScalarLine(line, snap)
}

func parseSensEntries(text string, slots map[ScopeType]ScopeSlotValue) {
	for _, match := range reParenEntry.FindAllStringSubmatch(text, -1) {
		nm := reSensName.FindStringSubmatch(match[1])
		if len(nm) < 2 {
			continue
		}
		scope, ok := scopeNameLookup[strings.ToLower(nm[1])]
		if !ok {
			continue
		}
		slot := ScopeSlotValue{Scope: scope}
		slot.Slider, _ = matchFiniteFloat(reSensSlider, match[1])
		slot.LastConverted, _ = matchFiniteFloat(reSensLC, match[1])
		slots[scope] = slot
	}
}

func matchFiniteFloat(re *regexp.Regexp, s string) (float64, bool) {
	if m := re.FindStringSubmatch(s); len(m) >= 2 {
		v, err := strconv.ParseFloat(m[1], 64)
		return v, err == nil && isFinite(v)
	}
	return 0, false
}

func parseScalarLine(line string, snap *INISnapshot) {
	key, val, ok := strings.Cut(line, "=")
	if !ok {
		return
	}
	val = strings.TrimSpace(val)
	switch strings.ToLower(strings.TrimSpace(key)) {
	case "fpscamerafov":
		if f, err := strconv.ParseFloat(val, 64); err == nil && isFinite(f) {
			snap.FPPFOV, snap.HasFPPFOV = f, true
		}
	case "verticalsensitivitymultiplier", "mouseverticalsensitivitymultiplier":
		if f, err := strconv.ParseFloat(val, 64); err == nil && isFinite(f) {
			snap.VerticalMultiplier, snap.HasVertical = f, true
		}
	case "resolutionsizex", "resolutionsizey":
		assignResolution(strings.ToLower(strings.TrimSpace(key)), val, snap)
	}
}

func assignResolution(key, val string, snap *INISnapshot) {
	n, err := strconv.Atoi(val)
	if err != nil || n <= 0 {
		return
	}
	if key == "resolutionsizex" {
		snap.ScreenWidth = n
	} else {
		snap.ScreenHeight = n
	}
}

func finalizeKeyCheck(raw string, snap *INISnapshot) {
	var foundAim, aimRMB, foundADS, adsRMB bool
	for _, idx := range reActionName.FindAllStringSubmatchIndex(raw, -1) {
		name := strings.ToLower(raw[idx[2]:idx[3]])
		hasRMB := strings.Contains(strings.ToLower(balancedParenBlock(raw, idx[0])), "rightmousebutton")
		if name == "aim" {
			foundAim, aimRMB = true, aimRMB || hasRMB
		}
		if name == "ads" || name == "toggleads" {
			foundADS, adsRMB = true, adsRMB || hasRMB
		}
	}
	if foundAim && foundADS {
		snap.HasKeyCheck, snap.SameAimADSKey = true, aimRMB && adsRMB
	}
}

func balancedParenBlock(s string, pos int) string {
	start := strings.LastIndexByte(s[:pos], '(')
	if start < 0 {
		return s[pos:]
	}
	for i, depth := start, 0; i < len(s); i++ {
		switch s[i] {
		case '(':
			depth++
		case ')':
			depth--
			if depth == 0 {
				return s[start : i+1]
			}
		}
	}
	return s[start:]
}

// CompareProfiles builds per-scope slider diffs between current INI values and recommendations.
func CompareProfiles(current INISnapshot, recommended PUBGSensitivityProfile) []SensitivityDiffRow {
	specs := defaultScopeSpecs()
	rows := make([]SensitivityDiffRow, 0, len(AllScopes))
	for _, scope := range AllScopes {
		rec, ok := recommended.Slots[scope]
		if !ok {
			continue
		}
		cur, hasCur := current.Slots[scope]
		delta := 0.0
		if hasCur {
			delta = roundTo(rec.Slider-cur.Slider, 2)
		}
		rows = append(rows, SensitivityDiffRow{
			Scope: scope, Field: specs[scope].ININame, CurrentSlider: cur.Slider,
			RecommendedSlider: rec.Slider, RecommendedLC: rec.LastConverted, Delta: delta, HasCurrent: hasCur,
		})
	}
	return rows
}

// AuditSetup evaluates OS mouse settings, INI configuration, and optional DPI test results.
func AuditSetup(snap INISnapshot, sys SystemMouseAudit, dpi *DPITestResult) []AuditFinding {
	out := make([]AuditFinding, 0, 6)
	if sys.Supported {
		out = append(out, auditSys(sys)...)
	}
	out = append(out, auditFOV(snap), auditVertical(snap))
	if snap.HasKeyCheck {
		out = append(out, auditAimADSKey(snap))
	}
	if dpi != nil {
		out = append(out, auditDPI(*dpi))
	}
	return out
}

func auditSys(sys SystemMouseAudit) []AuditFinding {
	epp := AuditFinding{Code: "windows_epp", Title: "Enhance Pointer Precision", Severity: AuditOK, Current: "Disabled", Target: "Disabled", Detail: "Raw 1:1 tracking enabled."}
	if sys.EnhancePointerPrecision {
		epp.Severity, epp.Current, epp.Detail = AuditError, "Enabled", "Disable Enhance Pointer Precision in Windows Mouse Settings."
	}
	spd := AuditFinding{Code: "windows_pointer_speed", Title: "Windows Pointer Speed", Severity: AuditOK, Current: strconv.Itoa(sys.PointerSpeed), Target: "10 (6/11)", Detail: "Neutral 6/11 pointer scaling."}
	if sys.PointerSpeed != targetWinSpeed {
		spd.Severity, spd.Detail = AuditWarning, "Set Windows pointer speed to 10 (6/11) to avoid software scaling."
	}
	return []AuditFinding{epp, spd}
}

func auditFOV(snap INISnapshot) AuditFinding {
	f := AuditFinding{Code: "fpp_fov", Title: "FPP Camera FOV", Severity: AuditWarning, Target: "90-103"}
	if !snap.HasFPPFOV {
		f.Current, f.Detail = "Missing", "FpsCameraFov not found; verify FPP FOV is 90-103."
		return f
	}
	f.Current = fmt.Sprintf("%.1f", snap.FPPFOV)
	if snap.FPPFOV >= minOKFOVDeg && snap.FPPFOV <= maxOKFOVDeg {
		f.Severity, f.Detail = AuditOK, "FPP FOV is within the competitive 90-103 range."
	} else if snap.FPPFOV < minWarnFOVDeg {
		f.Detail = "FPP FOV below 85 narrows peripheral awareness; consider 90-103."
	} else {
		f.Detail = "FPP FOV is outside the recommended 90-103 range."
	}
	return f
}

func auditVertical(snap INISnapshot) AuditFinding {
	f := AuditFinding{Code: "vertical_multiplier", Title: "Vertical Sensitivity Multiplier", Severity: AuditWarning, Target: "1.00-1.20"}
	if !snap.HasVertical {
		f.Current, f.Detail = "Missing", "VerticalSensitivityMultiplier missing; verify 1.00-1.20."
		return f
	}
	f.Current = fmt.Sprintf("%.2f", snap.VerticalMultiplier)
	if snap.VerticalMultiplier < minOKVert || snap.VerticalMultiplier > maxOKVert {
		f.Detail = "Vertical multiplier is outside 1.00-1.25 and may hurt consistency."
	} else {
		f.Severity, f.Detail = AuditOK, "Vertical multiplier is within the stable competitive range."
	}
	return f
}

func auditAimADSKey(snap INISnapshot) AuditFinding {
	if snap.SameAimADSKey {
		return AuditFinding{Code: "aim_ads_key", Title: "Aim / ADS Key Separation", Severity: AuditWarning, Current: "Shared RightMouseButton", Target: "Separate Aim and ADS keys", Detail: "Split Aim and ADS keys to remove hold-delay before entering ADS."}
	}
	return AuditFinding{Code: "aim_ads_key", Title: "Aim / ADS Key Separation", Severity: AuditOK, Current: "Separated", Target: "Separate Aim and ADS keys", Detail: "Aim and ADS do not share RightMouseButton."}
}

func auditDPI(dpi DPITestResult) AuditFinding {
	f := AuditFinding{Code: "dpi_deviation", Title: "Measured DPI Deviation", Severity: AuditOK, Current: fmt.Sprintf("%.1f%%", dpi.DeviationPct), Target: "<= 5.0%", Detail: "Measured DPI matches nominal DPI within 5%."}
	if math.Abs(dpi.DeviationPct) > maxDPIDeviation {
		f.Severity, f.Detail = AuditWarning, "Measured DPI deviates >5% from nominal; use MeasuredDPI."
	}
	return f
}
