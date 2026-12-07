//go:build windows

package desktop

import (
	"strings"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
)

// Map codes come from https://github.com/pubg/api-assets/blob/master/dictionaries/telemetry/mapName.json.
var reviewMapNames = map[string]string{
	"baltic_main":     "Erangel",
	"chimera_main":    "Paramo",
	"desert_main":     "Miramar",
	"dihorotok_main":  "Vikendi",
	"erangel_main":    "Erangel",
	"heaven_main":     "Haven",
	"kiki_main":       "Deston",
	"neon_main":       "Rondo",
	"range_main":      "Camp Jackal",
	"savage_main":     "Sanhok",
	"summerland_main": "Karakin",
	"tiger_main":      "Taego",
}

func reviewMapName(value string) string {
	value = strings.TrimSpace(value)
	if value == "" {
		return locales.UnknownMap()
	}
	if name, ok := reviewMapNames[strings.ToLower(value)]; ok {
		return name
	}
	return value
}

func reviewModeName(value string) string {
	value = strings.TrimSpace(value)
	switch strings.ToLower(value) {
	case "":
		return locales.UnknownMode()
	case "solo":
		return locales.ModeSolo()
	case "duo":
		return locales.ModeDuo()
	case "squad":
		return locales.ModeSquad()
	default:
		return value
	}
}
