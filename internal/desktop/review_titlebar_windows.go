//go:build windows

package desktop

import (
	"fmt"
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo/ui"
)

const (
	reviewTitleNoticeBoxSize  = 7 * sunbeam.SpaceUnit
	reviewTitleNoticeIconSize = 4 * sunbeam.SpaceUnit
)

// Lucide Triangle Alert, Circle Alert, and Info glyphs for title bar notices.
var (
	reviewNoticeWarningIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>`))
	reviewNoticeErrorIcon   = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>`))
	reviewNoticeInfoIcon    = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>`))
)

type reviewNoticeKind uint8

const (
	reviewNoticeNone reviewNoticeKind = iota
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

func (a *app) reviewTitleBarLeft(c *ui.Context) {
	r := &a.review
	notice := resolveReviewTitleNotice(r)
	ui.Row(c).Grow(1).MinWidth(0).FillHeight().AlignItems(ui.Center).
		PaddingLeft(reviewInset).Gap(sunbeam.SpaceTileInset).Children(func() {
		if notice.kind != reviewNoticeNone {
			reviewTitleBarNoticeIcon(c, notice)
		}
		a.reviewTitleBarMatchRegion(c)
	})
}

func (a *app) reviewTitleBarMatchRegion(c *ui.Context) {
	r := &a.review
	ui.Row(c).Grow(1).MinWidth(0).FillHeight().AlignItems(ui.Center).
		Gap(sunbeam.SpaceTileInset).DragWindow().Children(func() {
		if r.selected.ID == "" {
			return
		}
		summary := r.summaries[r.selected.ID]
		played := reviewPlayedAgo(c, reviewPlayedAt(r.selected, summary))
		info := formatReviewTitleMatchInfo(r.selected, summary, played)
		renderReviewTitleMatchInfo(c, info)
	})
}

func renderReviewTitleMatchInfo(c *ui.Context, info reviewTitleMatchInfo) {
	colors := sunbeam.Colors(c)
	titleStyle := sunbeam.TypeLabelMD
	if info.placement != "" {
		ui.Text(c, info.placement).FontSize(titleStyle.Size).FontWeight(titleStyle.Weight).
			LineHeight(titleStyle.LineHeight).TextColor(colors.Primary).
			FontFeatures("tnum").SingleLine().Shrink(0).IgnoreInput(true)
	}
	if info.mapName != "" {
		ui.Text(c, info.mapName).FontSize(titleStyle.Size).FontWeight(titleStyle.Weight).
			LineHeight(titleStyle.LineHeight).TextColor(colors.Foreground).
			SingleLine().Shrink(0).IgnoreInput(true)
	}
	if info.meta != "" {
		reviewMuted(c, "·").SingleLine().Shrink(0).IgnoreInput(true)
		reviewMuted(c, info.meta).FontFeatures("tnum").SingleLine().MinWidth(0).IgnoreInput(true)
	}
}

func reviewTitleBarNoticeIcon(c *ui.Context, notice reviewTitleNotice) {
	palette := sunbeam.Colors(c)
	icon, tint := reviewNoticeVisual(palette, notice.kind)
	badge := ui.Box(c).Size(reviewTitleNoticeBoxSize, reviewTitleNoticeBoxSize).
		Shrink(0).Center().Radius(sunbeam.RadiusFocus).Focusable().
		Role(ui.RoleStatus).Label(notice.text).Description(notice.text)
	if badge.Hovered() || badge.Focused() {
		badge.Background(palette.FlatFaceHover)
	}
	sunbeam.Tooltip(badge, notice.text).Children(func() {
		ui.Icon(c, icon).Size(reviewTitleNoticeIconSize, reviewTitleNoticeIconSize).
			TextColor(tint).PassThrough().AccessHidden(true)
	})
}

func reviewNoticeVisual(p *sunbeam.Palette, kind reviewNoticeKind) (*ui.SVG, ui.Color) {
	const errorTint = 0.25
	switch kind {
	case reviewNoticeError:
		return reviewNoticeErrorIcon, p.Danger.Mix(p.Foreground, errorTint)
	case reviewNoticeWarning:
		return reviewNoticeWarningIcon, p.Primary
	default:
		return reviewNoticeInfoIcon, p.Info
	}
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
	case locales.Working(), locales.TelemetryFetching(), locales.TelemetryImported(),
		locales.TelemetryImportedAligned(), locales.SavedAlignment():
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
		return reviewTitleNotice{kind: reviewNoticeInfo, text: locales.TelemetryFetching()}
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
	mode := joinKnownTokens(" ", unknown, team, view)
	if mode != "" {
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
