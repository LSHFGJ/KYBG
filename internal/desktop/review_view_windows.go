//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

const (
	reviewTitleBarHeight         = 12 * sunbeam.SpaceUnit
	reviewSplitterWidth          = 2 * sunbeam.SpaceUnit
	reviewResizeStep             = 2 * sunbeam.SpaceTileInset
	reviewVideoHeight            = 90 * sunbeam.SpaceUnit
	reviewVideoMinHeight         = 60 * sunbeam.SpaceUnit
	reviewTimelineSpace          = 4 * sunbeam.SpaceUnit
	reviewLowerMinHeight         = 24 * sunbeam.SpaceUnit
	reviewLowerExpandedMinHeight = 36 * sunbeam.SpaceUnit
	reviewInset                  = sunbeam.SpaceCardInsetSM
	reviewGap                    = 2 * sunbeam.SpaceUnit
	reviewSettingsSize           = 10 * sunbeam.SpaceUnit
	reviewFooterIconSize         = 4.5 * sunbeam.SpaceUnit
)

// Lucide Settings glyph, matching the rest of the Sunbeam icon set.
var reviewSettingsIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.38a2 2 0 0 0-.73-2.73l-.15-.09a2 2 0 0 1-1-1.74v-.51a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/></svg>`))

func (a *app) reviewView(c *ui.Context) {
	r := &a.review
	ui.Row(c).Fill().AlignItems(ui.Stretch).Children(func() {
		history := ui.Column(c).Shrink(0)
		windowWidth, _ := c.Size()
		width := r.reviewSplitter(c, windowWidth)
		history.Width(width).Role(ui.RoleGroup).Label(locales.MatchHistory()).Children(func() {
			reviewMatchTable(c, &r.table, reviewTableProps{
				Recordings: r.recordings, SelectedID: r.selected.ID, Select: a.selectReviewRecording,
				Width: width, AssetPackDir: a.map3dCfg.PackDir, Stats: r.summaries,
				Starred: a.starredRecordings, ToggleStar: a.toggleReviewStar, Busy: r.busy,
			}).MinHeight(0).Clip()
			a.reviewHistoryFooter(c, width)
		})
		a.reviewPane(c)
	})
	a.reviewSettingsDialog(c)
	a.reviewImportDialog(c)
	a.reviewAlignmentDialog(c)
	sunbeam.Dialog(c, &r.accountDialog, locales.AddReviewAccount(), func() {
		a.reviewAccountForm(c)
	})
	if !r.accountDialog {
		r.cancelAccountCheck()
	}
	a.reviewRemoveAccountDialog(c)
}

func (a *app) reviewHistoryFooter(c *ui.Context, width float32) {
	ui.Column(c).FillWidth().Height(reviewBarHeight(c)).Shrink(0).Children(func() {
		sunbeam.Divider(c).Shrink(0).PassThrough()
		ui.Row(c).FillWidth().Grow(1).AlignItems(ui.Center).PaddingX(sunbeam.SpaceUnit).Gap(sunbeam.SpaceUnit).Children(func() {
			accountWidth := width - reviewRecorderTriggerWidth - 2*reviewSettingsSize - 6*sunbeam.SpaceUnit
			a.reviewAccountSelector(c, accountWidth)
			ui.Spacer(c).Grow(1)
			a.reviewRecorderStatusControl(c)
			a.reviewImportButton(c)
			a.reviewSettingsButton(c)
		})
	})
}

// Footer actions use Sunbeam's ghost treatment on flat window chrome.
func reviewFooterIconStyle(c *ui.Context, button ui.Element) {
	if !button.Hovered() && !button.Pressed() {
		button.Background(ui.Transparent).TextColor(sunbeam.Colors(c).MutedForeground)
	}
}

func (r *reviewState) reviewSplitter(c *ui.Context, windowWidth float32) float32 {
	minimum, maximum := reviewHistoryWidthRange(windowWidth)
	width := min(max(r.historyWidth, minimum), maximum)
	handle := ui.Box(c).Width(reviewSplitterWidth).FillHeight().Shrink(0).
		Role(ui.RoleSplitter).Orientation(ui.Vertical).Label(locales.ResizeMatchHistory()).
		Cursor(ui.CursorResizeEW).Focusable().FocusRing(true).FocusRingOffset(-sunbeam.SpaceHairline)
	dx, _, _ := handle.Dragged()
	switch {
	case handle.Shortcut(0, ui.KeyLeft):
		dx = -reviewResizeStep
	case handle.Shortcut(0, ui.KeyRight):
		dx = reviewResizeStep
	}
	resized := min(max(width+dx, minimum), maximum)
	if resized != width {
		r.historyWidth = resized
	}
	handle.Range(float64(minimum), float64(maximum), float64(resized)).Step(float64(reviewResizeStep))
	ink := sunbeam.Colors(c).Border
	if handle.Hovered() || handle.Pressed() {
		ink = sunbeam.Colors(c).MutedForeground
	}
	handle.Draw(func(p *ui.Painter, bounds ui.Rect) {
		bounds.W = sunbeam.SpaceHairline
		p.Fill(bounds, ink, 0)
	})
	return resized
}

func (a *app) toggleReviewStar(id string) {
	if a.starredRecordings == nil {
		a.starredRecordings = make(map[string]bool)
	}
	if a.starredRecordings[id] {
		delete(a.starredRecordings, id)
	} else {
		a.starredRecordings[id] = true
	}
	a.window.Invalidate()
}

func (a *app) reviewPane(c *ui.Context) {
	ui.Column(c).Grow(1).MinWidth(0).MinHeight(0).Children(func() {
		a.reviewTitleBar(c)
		ui.Column(c).AlignSelf(ui.Stretch).Margin(0, 0, 0, sunbeam.SpaceHairline-reviewSplitterWidth).Shrink(0).Children(func() {
			a.reviewPreview(c)
		})
		reviewPaneDivider(c, 0)
		ui.Column(c).Grow(1).MinHeight(0).Padding(reviewGap, reviewInset, reviewGap, reviewInset).Gap(reviewTimelineSpace).Children(func() {
			reviewTimelineBar(c, &a.review.timeline, a.reviewTimelineProps(c.Now()))
			if a.review.map3d.mode != map3dModeVideo {
				a.map3dToolbar(c)
			}
		})
	})
}

func (a *app) reviewTitleBar(c *ui.Context) {
	bar := c.TitleBar()
	ui.Column(c).FillWidth().Height(reviewBarHeight(c)).Shrink(0).Children(func() {
		ui.Row(c).FillWidth().Grow(1).AlignItems(ui.Center).PaddingRight(bar.Right + reviewGap).Children(func() {
			a.reviewTitleBarLeft(c)
			a.reviewModeSwitcher(c)
			if !a.reviewAutoImportRetry(c) {
				a.reviewAlignmentButton(c)
			}
			a.reviewOpenPlayerButton(c)
		})
		reviewPaneDivider(c, 0)
	})
}

func reviewBarHeight(c *ui.Context) float32 {
	return max(reviewTitleBarHeight, c.TitleBar().Height)
}

func reviewPaneDivider(c *ui.Context, inset float32) {
	ui.Row(c).Height(sunbeam.SpaceHairline).AlignSelf(ui.Stretch).Shrink(0).
		Margin(0, -inset, 0, -inset-reviewSplitterWidth).PassThrough().Children(func() {
		sunbeam.Divider(c).PassThrough()
	})
}

func (a *app) reviewPreview(c *ui.Context) {
	_, windowHeight := c.Size()
	lowerReserve := reviewLowerMinHeight
	if a.review.timeline.expanded {
		lowerReserve = reviewLowerExpandedMinHeight
	}
	if a.review.map3d.mode != map3dModeVideo {
		lowerReserve += map3dToolbarReserveHeight
	}
	available := windowHeight - reviewBarHeight(c) - lowerReserve - 4*reviewTimelineSpace
	height := min(reviewVideoHeight, max(reviewVideoMinHeight, available))
	if a.review.map3d.mode == map3dModeVideo {
		a.review.map3d.overlaySnapshot = nil
		a.review.map3d.host.hide()
		a.reviewVideoSurface(c, height)
		return
	}
	a.renderMap3DReviewArea(c, height)
}

func reviewMuted(c *ui.Context, label string) ui.Element {
	style := sunbeam.TypeBodySM
	return ui.Text(c, label).FontSize(style.Size).FontWeight(style.Weight).
		LineHeight(style.LineHeight).TextColor(sunbeam.Colors(c).MutedForeground)
}
