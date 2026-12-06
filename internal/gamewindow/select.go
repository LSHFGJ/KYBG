package gamewindow

import "strings"

const (
	unrealWindowClass = "UnrealWindow"
	expectedExeSuffix = "/tslgame/binaries/win64/tslgame.exe"

	wsChild           uint32 = 0x40000000
	wsExTransparent   uint32 = 0x00000020
	wsExToolWindow    uint32 = 0x00000080
	wsExNoActivate    uint32 = 0x08000000
	forbiddenExStyles        = wsExToolWindow | wsExNoActivate | wsExTransparent

	minWindowWidth  int32 = 100
	minWindowHeight int32 = 100
)

type windowInfo struct {
	hwnd      uintptr
	pid       uint32
	exePath   string
	className string
	title     string
	style     uint32
	exStyle   uint32
	width     int32
	height    int32
	visible   bool
	owned     bool
	minimized bool
}

func findWith(
	enum func() ([]uintptr, error),
	inspect func(uintptr) (windowInfo, bool),
) (Target, bool, error) {
	state, found, err := findStateWith(enum, inspect)
	return state.Target, found, err
}

func findStateWith(
	enum func() ([]uintptr, error),
	inspect func(uintptr) (windowInfo, bool),
) (State, bool, error) {
	handles, err := enum()
	if err != nil {
		return State{}, false, err
	}
	candidates := make([]windowInfo, 0, 2)
	for _, hwnd := range handles {
		info, ok := inspect(hwnd)
		if ok && isEligibleWindow(info) {
			candidates = append(candidates, info)
		}
	}
	state, found := selectMainState(candidates)
	return state, found, nil
}

func isEligibleWindow(w windowInfo) bool {
	if !hasPlayableStyles(w) {
		return false
	}
	if w.className != unrealWindowClass {
		return false
	}
	if w.width < minWindowWidth || w.height < minWindowHeight {
		return false
	}
	return isSteamGameExecutable(w.exePath)
}

func hasPlayableStyles(w windowInfo) bool {
	if !w.visible || w.owned {
		return false
	}
	if (w.style & wsChild) != 0 {
		return false
	}
	return (w.exStyle & forbiddenExStyles) == 0
}

func selectMain(candidates []windowInfo) (Target, bool) {
	state, found := selectMainState(candidates)
	return state.Target, found
}

func selectMainState(candidates []windowInfo) (State, bool) {
	if len(candidates) == 0 {
		return State{}, false
	}
	best := candidates[0]
	for _, candidate := range candidates[1:] {
		if isBetterCandidate(candidate, best) {
			best = candidate
		}
	}
	return State{Target: Target{HWND: best.hwnd, PID: best.pid}, Minimized: best.minimized}, true
}

func isBetterCandidate(next, current windowInfo) bool {
	nextArea := int64(next.width) * int64(next.height)
	currArea := int64(current.width) * int64(current.height)
	if nextArea != currArea {
		return nextArea > currArea
	}
	if next.minimized != current.minimized {
		return !next.minimized
	}
	return titleScore(next.title) > titleScore(current.title)
}

func titleScore(title string) int {
	lower := strings.ToLower(strings.TrimSpace(title))
	if lower == "" {
		return 0
	}
	if strings.Contains(lower, "pubg") || strings.Contains(lower, "battlegrounds") {
		return 2
	}
	return 1
}
