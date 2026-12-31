//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	s "github.com/egoist/mygo/style"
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
	reviewLowerExpandedMinHeight = 46 * sunbeam.SpaceUnit
	reviewInset                  = sunbeam.SpaceCardInsetSM
	reviewGap                    = 2 * sunbeam.SpaceUnit
	reviewSettingsSize           = 10 * sunbeam.SpaceUnit
	reviewFooterIconSize         = 4.5 * sunbeam.SpaceUnit
)

// Lucide Settings glyph, matching the rest of the Sunbeam icon set.
var reviewSettingsIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.38a2 2 0 0 0-.73-2.73l-.15-.09a2 2 0 0 1-1-1.74v-.51a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/></svg>`))

func (a *app) reviewView() {
	c := ui.Current()
	widthVal := ui.NewMemo(func() float32 {
		minimum, maximum := reviewHistoryWidthRange(c.Size().Get().Width)
		return min(max(a.sig.historyWidth.Get(), minimum), maximum)
	})
	ui.Row().Style(s.Width(s.Fill), s.Height(s.Fill), s.Align(s.Stretch)).Children(func() {
		ui.Column().Role(ui.RoleGroup).Label(locales.MatchHistory()).Style(
			s.NoShrink(true),
			s.Width(func() s.Length { return s.Px(widthVal.Get()) }),
		).Children(func() {
			a.reviewMatchTableView(widthVal)
			a.reviewHistoryFooter(widthVal)
		})
		a.reviewSplitter(widthVal)
		a.reviewPane()
	})
	a.reviewSettingsDialog()
	a.reviewImportDialog()
	sunbeam.Dialog(a.sig.accountDialog, locales.AddReviewAccount(), func() {
		a.reviewAccountForm()
	})
	a.reviewRemoveAccountDialog()
}

func (a *app) reviewHistoryFooter(widthVal *ui.Memo[float32]) {
	ui.Column().Style(
		s.Width(s.Fill),
		s.Height(func() s.Length { return s.Px(reviewBarHeight()) }),
		s.NoShrink(true),
	).Children(func() {
		sunbeam.Divider().Style(s.NoShrink(true)).PassThrough(true)
		ui.Row().Style(
			s.Width(s.Fill),
			s.Grow(1),
			s.Align(s.Center),
			s.PaddingX(sunbeam.SpaceUnit),
			s.Gap(sunbeam.SpaceUnit),
		).Children(func() {
			accountWidth := ui.NewMemo(func() float32 {
				return max(0, widthVal.Get()-reviewRecorderTriggerWidth-3*reviewSettingsSize-7*sunbeam.SpaceUnit)
			})
			a.reviewAccountSelector(accountWidth)
			ui.Spacer().Style(s.Grow(1))
			a.reviewRecorderStatusControl()
			a.reviewCalibrationButton()
			a.reviewImportButton()
			a.reviewSettingsButton()
		})
	})
}

func (a *app) reviewCalibrationButton() {
	trigger := sunbeam.IconButton(calCrosshairSVG, "Calibration Lab")
	reviewFooterIconStyle(trigger)
	trigger.OnClick(a.openCalibrationLab)
}

func reviewFooterIconStyle(button ui.Element) {
	button.Style(
		s.Background(s.Transparent),
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			return s.Of(
				s.TextColor(p.MutedForeground),
				s.Hover(s.Background(p.FlatFaceHover), s.TextColor(p.Foreground)),
				s.Pressed(s.Background(p.FlatFacePressed), s.TextColor(p.Foreground)),
			)
		}),
	)
}

func (a *app) reviewSplitter(widthVal *ui.Memo[float32]) {
	c := ui.Current()
	active := ui.NewSignal(false)
	dragging := false
	dragStartX := float32(0)
	dragStartW := float32(0)
	resize := func(next float32) {
		minimum, maximum := reviewHistoryWidthRange(c.Size().Peek().Width)
		clamped := min(max(next, minimum), maximum)
		a.sig.historyWidth.Set(clamped)
	}
	handle := ui.Box().Style(
		s.Width(reviewSplitterWidth),
		s.Height(s.Fill),
		s.NoShrink(true),
		s.Cursor(s.CursorResizeEW),
	).Role(ui.RoleSplitter).Orientation(ui.Vertical).Label(locales.ResizeMatchHistory()).
		Focusable().FocusRing(true).FocusRingOffset(-sunbeam.SpaceHairline)
	handle.OnHover(func(in bool) {
		active.Set(in || dragging)
		handle.Repaint()
	}).OnPointer(func(ev ui.PointerEvent) {
		switch ev.Kind {
		case ui.PointerPress:
			dragging = true
			dragStartX = handle.Bounds().X + ev.X
			dragStartW = widthVal.Peek()
			active.Set(true)
			handle.Repaint()
		case ui.PointerMove:
			if dragging {
				resize(dragStartW + (handle.Bounds().X + ev.X - dragStartX))
			}
		case ui.PointerRelease, ui.PointerCancel:
			dragging = false
			active.Set(false)
			handle.Repaint()
		}
	}).OnShortcut(0, ui.KeyLeft, func() {
		resize(widthVal.Peek() - reviewResizeStep)
	}).OnShortcut(0, ui.KeyRight, func() {
		resize(widthVal.Peek() + reviewResizeStep)
	}).Draw(func(p *ui.Painter, bounds ui.Rect) {
		colors := sunbeam.Colors()
		ink := colors.Border
		if active.Peek() {
			ink = colors.MutedForeground
		}
		bounds.W = sunbeam.SpaceHairline
		p.Fill(bounds, ink, 0)
	})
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
	a.notifyCatalog()
}

func (a *app) reviewPane() {
	ui.Column().Style(s.Grow(1), s.MinWidth(0), s.MinHeight(0)).Children(func() {
		a.reviewTitleBar()
		ui.Column().Style(
			s.AlignSelf(s.Stretch),
			s.Margin(0, 0, 0, sunbeam.SpaceHairline-reviewSplitterWidth),
			s.NoShrink(true),
		).Children(func() {
			a.reviewPreview()
		})
		reviewPaneDivider(0)
		ui.Column().Style(
			s.Grow(1),
			s.MinHeight(0),
			s.Padding(reviewGap, reviewInset, reviewGap, reviewInset),
			s.Gap(reviewTimelineSpace),
		).Children(func() {
			a.reviewTimelineSection()
			ui.Show(func() bool { return a.sig.map3dMode.Get() != map3dModeVideo }, func() {
				a.map3dToolbar()
			})
		})
	})
}

func (a *app) reviewTitleBar() {
	c := ui.Current()
	ui.Column().Style(
		s.Width(s.Fill),
		s.Height(func() s.Length { return s.Px(reviewBarHeight()) }),
		s.NoShrink(true),
	).Children(func() {
		ui.Row().Style(
			s.Width(s.Fill),
			s.Grow(1),
			s.Align(s.Center),
			s.PaddingRight(func() float32 { return c.TitleBar().Get().Right + reviewGap }),
		).Children(func() {
			a.reviewTitleBarLeft()
			a.reviewModeSwitcher()
			a.reviewAutoImportRetry()
		})
		reviewPaneDivider(0)
	})
}

func reviewBarHeight() float32 {
	return max(reviewTitleBarHeight, ui.Current().TitleBar().Get().Height)
}

func reviewPaneDivider(inset float32) {
	ui.Row().Style(
		s.Height(sunbeam.SpaceHairline),
		s.AlignSelf(s.Stretch),
		s.NoShrink(true),
		s.Margin(0, -inset, 0, -inset-reviewSplitterWidth),
	).PassThrough(true).Children(func() {
		sunbeam.Divider().PassThrough(true)
	})
}

func (a *app) reviewPreviewHeight() float32 {
	c := ui.Current()
	windowHeight := c.Size().Get().Height
	lowerReserve := reviewLowerMinHeight
	if a.review.timeline.teamMode {
		lowerReserve = reviewLowerExpandedMinHeight
	}
	if a.sig.map3dMode.Get() != map3dModeVideo {
		lowerReserve += map3dToolbarReserveHeight
	}
	available := windowHeight - reviewBarHeight() - lowerReserve - 4*reviewTimelineSpace
	return min(reviewVideoHeight, max(reviewVideoMinHeight, available))
}

func (a *app) reviewPreview() {
	heightVal := ui.NewMemo(func() float32 {
		_ = a.sig.review.Get()
		return a.reviewPreviewHeight()
	})
	ui.Dynamic(func() {
		if a.sig.map3dMode.Get() == map3dModeVideo {
			a.reviewVideoSurface(heightVal)
			return
		}
		a.renderMap3DReviewArea(heightVal)
	})
}

func reviewMuted(label string) ui.Element {
	st := sunbeam.TypeBodySM
	return ui.Text(label).Style(
		s.FontSize(st.Size),
		s.FontWeight(st.Weight),
		s.LineHeight(st.LineHeight),
		s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }),
	)
}
