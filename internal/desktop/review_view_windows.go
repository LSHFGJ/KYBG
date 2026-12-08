//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

const (
	reviewPaneTopInset   = 2 * sunbeam.SpaceUnit
	reviewSplitterWidth  = 2 * sunbeam.SpaceUnit
	reviewResizeStep     = 2 * sunbeam.SpaceTileInset
	reviewVideoHeight    = 90 * sunbeam.SpaceUnit
	reviewVideoMinHeight = 60 * sunbeam.SpaceUnit
	reviewTimelineSpace  = 4 * sunbeam.SpaceUnit
	reviewLowerMinHeight = 20 * sunbeam.SpaceUnit
	reviewControlsHeight = 10 * sunbeam.SpaceUnit
	reviewInset          = sunbeam.SpaceCardInsetSM
	reviewGap            = 2 * sunbeam.SpaceUnit
)

func (a *app) reviewView(c *ui.Context) {
	r := &a.review
	ui.Row(c).Fill().AlignItems(ui.Stretch).Children(func() {
		history := ui.Column(c).Shrink(0)
		windowWidth, _ := c.Size()
		width := r.reviewSplitter(c, windowWidth)
		history.Width(width).Role(ui.RoleGroup).Label(locales.MatchHistory()).Children(func() {
			reviewMatchTable(c, &r.table, reviewTableProps{
				Recordings: r.recordings, SelectedID: r.selected.ID, Select: a.selectReviewRecording,
				Width: width, Stats: r.summaries, Starred: a.starredRecordings,
				ToggleStar: a.toggleReviewStar, Busy: r.busy,
			})
		})
		a.reviewPane(c)
	})
	sunbeam.Dialog(c, &r.telemetryOpen, locales.Telemetry(), func() {
		a.reviewTelemetry(c)
	})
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
		ui.Column(c).Grow(1).MinHeight(0).Padding(reviewPaneTopInset, reviewInset, 0, reviewInset).Gap(reviewTimelineSpace).Children(func() {
			a.reviewPreview(c)
			reviewTimelineBar(c, a.reviewTimelineProps())
			ui.Row(c).Height(sunbeam.SpaceHairline).AlignSelf(ui.Stretch).
				Margin(0, -reviewInset, 0, -reviewInset-reviewSplitterWidth).PassThrough().Children(func() {
				sunbeam.Divider(c).PassThrough()
			})
		})
	})
}

func (a *app) reviewActions(c *ui.Context) {
	r := &a.review
	if sunbeam.GhostButton(c, locales.Telemetry()).Disabled(r.selected.ID == "").Clicked() {
		r.telemetryOpen = true
	}
	if sunbeam.GhostButton(c, locales.RefreshRecordings()).Disabled(r.service == nil || r.busy).Clicked() {
		a.refreshReviewRecordings()
	}
	if sunbeam.GhostButton(c, locales.BackToRecorder()).Clicked() {
		a.closeReview()
	}
}

func (a *app) reviewPreview(c *ui.Context) {
	r := &a.review
	_, windowHeight := c.Size()
	wrappedControlsHeight := 2*reviewControlsHeight + reviewGap
	available := windowHeight - reviewPaneTopInset - wrappedControlsHeight - reviewLowerMinHeight - 6*reviewTimelineSpace
	height := min(reviewVideoHeight, max(reviewVideoMinHeight, available))
	ui.Column(c).FillWidth().Shrink(0).Children(func() {
		ui.Box(c).FillWidth().Height(height).Shrink(0).Center().Background(sunbeam.Substrate).Children(func() {
			a.reviewVideoSurface(c)
		})
		ui.Row(c).FillWidth().Wrap().AlignItems(ui.Center).Gap(reviewGap).Children(func() {
			a.reviewPlaybackControls(c)
			a.reviewActions(c)
		})
		if r.message != "" && !r.telemetryOpen {
			reviewMuted(c, r.message).FillWidth().SingleLine()
		}
	})
}

func reviewMuted(c *ui.Context, label string) ui.Element {
	style := sunbeam.TypeBodySM
	return ui.Text(c, label).FontSize(style.Size).FontWeight(style.Weight).
		LineHeight(style.LineHeight).TextColor(sunbeam.Colors(c).MutedForeground)
}
