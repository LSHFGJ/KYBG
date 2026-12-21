//go:build windows

package desktop

import (
	"fmt"
	"strings"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

type reviewNoticeKind uint8

const (
	reviewNoticeNone reviewNoticeKind = iota
	reviewNoticeProgress
	reviewNoticeInfo
	reviewNoticeWarning
	reviewNoticeError
)

type reviewTitleNotice struct {
	kind reviewNoticeKind
	text string
}

type reviewTitleMatchInfo struct {
	placement string
	mapName   string
	meta      string
}

func resolveReviewTitleNotice(r *reviewState) reviewTitleNotice {
	if r.settingsOpen || r.importOpen || r.alignmentOpen {
		return reviewTitleNotice{}
	}
	if r.message != "" {
		return reviewTitleNotice{kind: classifyReviewMessage(r.message), text: r.message}
	}
	if r.catalogError != "" {
		return reviewTitleNotice{kind: reviewNoticeError, text: r.catalogError}
	}
	return resolveReviewAutoImportNotice(r)
}

func classifyReviewMessage(message string) reviewNoticeKind {
	switch message {
	case locales.Working(), locales.TelemetryFetching():
		return reviewNoticeProgress
	case locales.TelemetryImported(), locales.TelemetryImportedAligned(), locales.SavedAlignment():
		return reviewNoticeInfo
	default:
		return reviewNoticeError
	}
}

func resolveReviewAutoImportNotice(r *reviewState) reviewTitleNotice {
	if r.selected.ID == "" || r.loaded || pubgmatchid.Normalize(r.selected.MatchID) == "" {
		return reviewTitleNotice{}
	}
	if r.autoImportRunningID == r.selected.ID {
		return reviewTitleNotice{kind: reviewNoticeProgress, text: locales.TelemetryFetching()}
	}
	if err := r.autoImports[r.selected.ID].err; err != nil {
		return reviewTitleNotice{kind: reviewNoticeError, text: reviewErrorMessage(err)}
	}
	if reviewAutoImportPlayer(r.selected, r.autoImportOwners) == "" {
		return reviewTitleNotice{kind: reviewNoticeWarning, text: locales.TelemetryWaitingForPlayer()}
	}
	return reviewTitleNotice{kind: reviewNoticeInfo, text: locales.TelemetryQueued()}
}

func formatReviewTitleMatchInfo(row recordinglibrary.Recording, summary pubgapi.MatchSummary, played string) reviewTitleMatchInfo {
	info := reviewTitleMatchInfo{mapName: reviewMapName(row.Map)}
	if summary.Placement != nil {
		info.placement = formatReviewTitlePlacement(*summary.Placement, summary.Entrants)
	}
	parts := appendReviewCombatParts(nil, summary)
	parts = appendReviewModeParts(parts, row.Mode, summary)
	if played != "" && played != locales.RelativeTimeUnknown() {
		parts = append(parts, played)
	}
	info.meta = strings.Join(parts, " · ")
	return info
}

func formatReviewTitlePlacement(place int, entrants *int) string {
	if entrants != nil {
		return locales.MatchPlacement(place, *entrants)
	}
	return fmt.Sprintf("#%d", place)
}

func appendReviewCombatParts(parts []string, summary pubgapi.MatchSummary) []string {
	if summary.Kills != nil {
		parts = append(parts, fmt.Sprintf("%d %s", *summary.Kills, locales.KillsColumn()))
	}
	if summary.Damage != nil {
		parts = append(parts, fmt.Sprintf("%.0f %s", *summary.Damage, locales.DamageHeader()))
	}
	return parts
}

func appendReviewModeParts(parts []string, recordedMode string, summary pubgapi.MatchSummary) []string {
	unknown := locales.RelativeTimeUnknown()
	team := reviewTeam(recordedMode, summary.GameMode)
	view := reviewPerspective(recordedMode, summary.GameMode)
	if mode := joinKnownTokens(" ", unknown, team, view); mode != "" {
		parts = append(parts, mode)
	}
	if queue := reviewQueue(summary.MatchType); queue != unknown {
		parts = append(parts, queue)
	}
	return parts
}

func joinKnownTokens(sep, unknown string, values ...string) string {
	out := make([]string, 0, len(values))
	for _, v := range values {
		if v != "" && v != unknown {
			out = append(out, v)
		}
	}
	return strings.Join(out, sep)
}
