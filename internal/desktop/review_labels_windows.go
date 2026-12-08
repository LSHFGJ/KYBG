//go:build windows

package desktop

import (
	"strings"
	"time"
	"unicode"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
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

func reviewPerspective(recordedMode, gameMode string) string {
	for index, value := range []string{gameMode, recordedMode} {
		tokens := reviewModeTokens(value)
		for _, token := range tokens {
			switch token {
			case "fpp":
				return locales.FPP()
			case "tpp":
				return locales.TPP()
			}
		}
		if index == 0 && reviewTeam("", gameMode) != locales.RelativeTimeUnknown() {
			return locales.TPP()
		}
	}
	return locales.RelativeTimeUnknown()
}

func reviewTeam(recordedMode, gameMode string) string {
	if reviewHasSoloSquad(gameMode) || reviewHasSoloSquad(recordedMode) {
		return locales.SoloSquad()
	}
	for _, value := range []string{gameMode, recordedMode} {
		for _, token := range reviewModeTokens(value) {
			switch token {
			case "solo":
				return locales.ModeSolo()
			case "duo":
				return locales.ModeDuo()
			case "squad":
				return locales.ModeSquad()
			}
		}
	}
	return locales.RelativeTimeUnknown()
}

func reviewHasSoloSquad(value string) bool {
	joined := strings.Join(reviewModeTokens(value), "")
	return strings.Contains(joined, "solosquad") || strings.Contains(joined, "1squad")
}

func reviewModeTokens(value string) []string {
	return strings.FieldsFunc(strings.ToLower(value), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsNumber(r)
	})
}

func reviewQueue(matchType string) string {
	switch strings.ToLower(strings.TrimSpace(matchType)) {
	case "official", "normal":
		return locales.NormalQueue()
	case "competitive", "ranked":
		return locales.RankedQueue()
	case "airoyale", "casual":
		return locales.CasualQueue()
	case "custom":
		return locales.CustomQueue()
	case "arcade":
		return locales.ArcadeQueue()
	case "seasonal":
		return locales.SeasonalQueue()
	default:
		return locales.RelativeTimeUnknown()
	}
}

func reviewPlayedAt(row recordinglibrary.Recording, summary pubgapi.MatchSummary) time.Time {
	if !summary.CreatedAt.IsZero() {
		return summary.CreatedAt
	}
	return row.Start
}
