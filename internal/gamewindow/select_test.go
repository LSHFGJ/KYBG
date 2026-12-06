package gamewindow

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func winPath(parts ...string) string {
	return strings.Join(parts, `\`)
}

func fixture(t *testing.T, manifest string) string {
	t.Helper()
	steamapps := filepath.Join(t.TempDir(), "steamapps")
	if err := os.MkdirAll(steamapps, 0700); err != nil {
		t.Fatal(err)
	}
	if manifest != "" {
		if err := os.WriteFile(filepath.Join(steamapps, "appmanifest_578080.acf"), []byte(manifest), 0600); err != nil {
			t.Fatal(err)
		}
	}
	return filepath.Join(steamapps, "common", "Renamed Game", "TslGame", "Binaries", "Win64", "TslGame.exe")
}

const validManifest = `"AppState" { "appid" "578080" "installdir" "renamed game" }`

func validWindow(exe string) windowInfo {
	return windowInfo{hwnd: 42, pid: 77, exePath: exe, className: unrealWindowClass, width: 1920, height: 1080, visible: true}
}

func TestSteamManifestPath(t *testing.T) {
	cases := []struct {
		name, path, install string
		want                bool
	}{
		{"standard", winPath("C:", "Steam", "steamapps", "common", "PUBG", "TslGame", "Binaries", "Win64", "TslGame.exe"), "PUBG", true},
		{"renamed and mixed case", winPath("E:", "Library", "SteamApps", "Common", "Renamed Game", "TSLGAME", "binaries", "WIN64", "tslgame.exe"), "Renamed Game", true},
		{"epic", winPath("D:", "Epic Games", "PUBG", "TslGame", "Binaries", "Win64", "TslGame.exe"), "", false},
		{"unverified clone", winPath("D:", "NetGames", "PUBG_Clone", "TslGame", "Binaries", "Win64", "TslGame.exe"), "", false},
		{"unc library", `\\server\library\steamapps\common\PUBG\TslGame\Binaries\Win64\TslGame.exe`, "PUBG", true},
		{"unc missing share", `\\server\\steamapps\common\PUBG\TslGame\Binaries\Win64\TslGame.exe`, "", false},
		{"device namespace", `\\?\C:\steamapps\common\PUBG\TslGame\Binaries\Win64\TslGame.exe`, "", false},
		{"relative", `steamapps/common/PUBG/TslGame/Binaries/Win64/TslGame.exe`, "", false},
		{"traversal", `C:/steamapps/common/PUBG/../TslGame/Binaries/Win64/TslGame.exe`, "", false},
		{"launcher", `C:/steamapps/common/PUBG/TslGame/Binaries/Win64/TslGame_BE.exe`, "", false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			_, install, got := steamManifestPath(tc.path)
			if got != tc.want || install != tc.install {
				t.Fatalf("got (%q, %v), want (%q, %v)", install, got, tc.install, tc.want)
			}
		})
	}
}

func TestUNCManifestAssociation(t *testing.T) {
	exe := `\\server\library\steamapps\common\Renamed Game\TslGame\Binaries\Win64\TslGame.exe`
	var got string
	reader := func(path string) ([]byte, error) { got = path; return []byte(validManifest), nil }
	if !isSteamGameExecutableWith(exe, reader) {
		t.Fatal("valid UNC library rejected")
	}
	if got != "//server/library/steamapps/appmanifest_578080.acf" {
		t.Fatalf("unexpected manifest: %q", got)
	}
	reader = func(string) ([]byte, error) { return nil, os.ErrNotExist }
	if isSteamGameExecutableWith(exe, reader) {
		t.Fatal("UNC library without manifest accepted")
	}
}

func TestSteamManifestValidation(t *testing.T) {
	cases := []struct {
		name, manifest string
		want           bool
	}{
		{"valid", `"AppState" { "appid" "578080" "installdir" "pUbG" "UserConfig" { "language" "english" } }`, true},
		{"comments", "// comment\n\"AppState\" { \"appid\" \"578080\" \"installdir\" \"PUBG\" }", true},
		{"wrong app", `"AppState" { "appid" "123" "installdir" "PUBG" }`, false},
		{"wrong directory", `"AppState" { "appid" "578080" "installdir" "Other" }`, false},
		{"nested fields", `"AppState" { "nested" { "appid" "578080" "installdir" "PUBG" } }`, false},
		{"duplicate", `"AppState" { "appid" "578080" "appid" "123" "installdir" "PUBG" }`, false},
		{"object duplicate", `"AppState" { "appid" { } "appid" "578080" "installdir" "PUBG" }`, false},
		{"truncated", `"AppState" { "appid" "578080" "installdir" "PUBG"`, false},
		{"trailing data", `"AppState" { "appid" "578080" "installdir" "PUBG" } "extra"`, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if got := matchesManifest(tc.manifest, "PUBG"); got != tc.want {
				t.Fatalf("got %v want %v", got, tc.want)
			}
		})
	}
}

func TestSteamExecutableRequiresSameLibraryManifest(t *testing.T) {
	if !isSteamGameExecutable(fixture(t, validManifest)) {
		t.Fatal("rejected valid manifest")
	}
	if isSteamGameExecutable(fixture(t, "")) {
		t.Fatal("accepted missing manifest")
	}
	otherLibrary := fixture(t, "")
	_ = fixture(t, validManifest)
	if isSteamGameExecutable(otherLibrary) {
		t.Fatal("accepted manifest in a different library")
	}
	if isSteamGameExecutable(fixture(t, `"AppState" { "appid" "578080" "installdir" "Other" }`)) {
		t.Fatal("accepted mismatched manifest")
	}
	foreign := filepath.Join(t.TempDir(), "Epic", "PUBG", "TslGame", "Binaries", "Win64", "TslGame.exe")
	if isSteamGameExecutable(foreign) {
		t.Fatal("accepted foreign storefront")
	}
}

func TestEligibleWindow(t *testing.T) {
	exe := fixture(t, validManifest)
	cases := []struct {
		name   string
		change func(*windowInfo)
		want   bool
	}{
		{"playable", func(*windowInfo) {}, true}, {"minimized", func(w *windowInfo) { w.minimized = true }, true},
		{"invisible", func(w *windowInfo) { w.visible = false }, false}, {"owned", func(w *windowInfo) { w.owned = true }, false},
		{"child", func(w *windowInfo) { w.style = wsChild }, false}, {"tool", func(w *windowInfo) { w.exStyle = wsExToolWindow }, false},
		{"noactivate", func(w *windowInfo) { w.exStyle = wsExNoActivate }, false}, {"transparent", func(w *windowInfo) { w.exStyle = wsExTransparent }, false},
		{"class", func(w *windowInfo) { w.className = "Other" }, false}, {"small", func(w *windowInfo) { w.width = 1 }, false},
		{"foreign exe", func(w *windowInfo) { w.exePath = filepath.Join(t.TempDir(), "Epic", "TslGame.exe") }, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			w := validWindow(exe)
			tc.change(&w)
			if got := isEligibleWindow(w); got != tc.want {
				t.Fatalf("got %v want %v", got, tc.want)
			}
		})
	}
}

func TestSelectionAndEnumeration(t *testing.T) {
	game := validWindow(fixture(t, validManifest))
	small := game
	small.hwnd = 3
	small.width = 640
	game.title = "PUBG"
	target, found, err := findWith(func() ([]uintptr, error) { return []uintptr{3, 42}, nil }, func(h uintptr) (windowInfo, bool) {
		if h == 3 {
			return small, true
		}
		return game, true
	})
	if err != nil || !found || target != (Target{HWND: 42, PID: 77}) {
		t.Fatalf("got %+v %v %v", target, found, err)
	}
	boom := errors.New("enumeration failed")
	_, _, err = findWith(func() ([]uintptr, error) { return nil, boom }, func(uintptr) (windowInfo, bool) { return windowInfo{}, false })
	if !errors.Is(err, boom) {
		t.Fatalf("got %v", err)
	}
	active := game
	active.hwnd = 43
	game.minimized = true
	target, found = selectMain([]windowInfo{game, active})
	if !found || target.HWND != active.hwnd {
		t.Fatal("selection failed")
	}
	game.minimized = false
	game.title = ""
	active.title = "PUBG"
	target, found = selectMain([]windowInfo{game, active})
	if !found || target.HWND != active.hwnd {
		t.Fatal("title tie breaker failed")
	}
}

func TestFindStateMinimized(t *testing.T) {
	game := validWindow(fixture(t, validManifest))
	game.minimized = true
	state, found, err := findStateWith(
		func() ([]uintptr, error) { return []uintptr{42}, nil },
		func(uintptr) (windowInfo, bool) { return game, true },
	)
	if err != nil || !found || !state.Minimized || state.Target.HWND != game.hwnd {
		t.Fatalf("expected minimized state preserved, got %+v %v %v", state, found, err)
	}
}
