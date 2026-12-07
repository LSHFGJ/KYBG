//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

const (
	reviewTitleBarHeight = 12 * sunbeam.SpaceUnit
	reviewSplitterWidth  = 2 * sunbeam.SpaceUnit
	minimumReviewPane    = 76 * sunbeam.SpaceUnit
	preferredReviewPane  = 88 * sunbeam.SpaceUnit
	reviewResizeStep     = 3 * sunbeam.SpaceUnit
	reviewInset          = sunbeam.SpaceCardInsetSM
	reviewGap            = 2 * sunbeam.SpaceUnit
)

func (a *app) reviewView(c *ui.Context) {
	r := &a.review
	ui.Row(c).Fill().AlignItems(ui.Stretch).Children(func() {
		history := ui.Column(c).Shrink(0)
		history.Width(r.reviewSplitter(c)).Children(func() {
			reviewMatchTable(c, &r.table, reviewTableProps{
				Recordings: r.recordings, SelectedID: r.selected.ID, Select: a.selectReviewRecording,
				Busy: r.busy,
			})
		})
		a.reviewPane(c)
	})
	sunbeam.Dialog(c, &r.telemetryOpen, locales.Telemetry(), func() {
		a.reviewTelemetry(c)
	})
}

func (r *reviewState) reviewSplitter(c *ui.Context) float32 {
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
	r.historyWidth = min(max(minimumReviewPane, r.historyWidth)+dx, preferredReviewPane)
	r.historyWidth = max(minimumReviewPane, r.historyWidth)
	handle.Range(float64(minimumReviewPane), float64(preferredReviewPane), float64(r.historyWidth)).Step(float64(reviewResizeStep))
	ink := sunbeam.Colors(c).Border
	if handle.Hovered() || handle.Pressed() {
		ink = sunbeam.Colors(c).MutedForeground
	}
	handle.Draw(func(p *ui.Painter, bounds ui.Rect) {
		bounds.W = sunbeam.SpaceHairline
		p.Fill(bounds, ink, 0)
	})
	return r.historyWidth
}

func (a *app) reviewPane(c *ui.Context) {
	ui.Column(c).Grow(1).MinWidth(0).MinHeight(0).Children(func() {
		a.reviewToolbar(c)
		ui.Column(c).Grow(1).MinHeight(0).Padding(0, reviewInset, 0, reviewInset).Gap(reviewGap).Children(func() {
			a.reviewPreview(c)
			reviewTimelineBar(c, a.reviewTimelineProps())
			ui.Row(c).Height(sunbeam.SpaceHairline).AlignSelf(ui.Stretch).
				Margin(0, -reviewInset, 0, -reviewInset-reviewSplitterWidth).PassThrough().Children(func() {
				sunbeam.Divider(c).PassThrough()
			})
		})
	})
}

func (a *app) reviewToolbar(c *ui.Context) {
	r := &a.review
	bar := c.TitleBar()
	ui.Row(c).FillWidth().Height(max(reviewTitleBarHeight, bar.Height)).Shrink(0).
		PaddingLeft(reviewInset).PaddingRight(bar.Right).AlignItems(ui.Center).Gap(reviewGap).Children(func() {
		if sunbeam.GhostButton(c, locales.BackToRecorder()).Clicked() {
			a.closeReview()
			return
		}
		if sunbeam.GhostButton(c, locales.RefreshRecordings()).Disabled(r.service == nil || r.busy).Clicked() {
			a.refreshReviewRecordings()
		}
		ui.Box(c).Grow(1).FillHeight().DragWindow()
		if sunbeam.GhostButton(c, locales.Telemetry()).Disabled(r.selected.ID == "").Clicked() {
			r.telemetryOpen = true
		}
	})
}

func (a *app) reviewPreview(c *ui.Context) {
	r := &a.review
	ui.Column(c).FillWidth().HeightPercent(66).MinHeight(0).Shrink(0).Children(func() {
		ui.Box(c).FillWidth().Grow(1).MinHeight(0).Center().Background(sunbeam.Substrate).Children(func() {
			a.reviewVideoSurface(c)
		})
		ui.Row(c).FillWidth().AlignItems(ui.Center).Gap(reviewGap).Children(func() {
			a.reviewPlaybackControls(c)
			if r.message != "" && !r.telemetryOpen {
				reviewMuted(c, r.message).Grow(1).MinWidth(0).SingleLine()
			}
		})
	})
}

func reviewMuted(c *ui.Context, label string) ui.Element {
	style := sunbeam.TypeBodySM
	return ui.Text(c, label).FontSize(style.Size).FontWeight(style.Weight).
		LineHeight(style.LineHeight).TextColor(sunbeam.Colors(c).MutedForeground)
}
