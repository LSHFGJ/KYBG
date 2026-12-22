//go:build windows

package desktop

import (
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	mygostyle "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

const (
	reviewTitleNoticeButtonSize float32 = 7 * sunbeam.SpaceUnit                             // 28 DIP (Sunbeam compact round button)
	reviewTitleNoticeIconSize   float32 = 3.5 * sunbeam.SpaceUnit                           // 14 DIP
	reviewTitlePopoverInset     float32 = sunbeam.SpaceCardInsetSM - sunbeam.SpaceTileInset // 16 DIP (RadiusFocus 22 - 16)
	reviewTitlePopoverMinWidth  float32 = 56 * sunbeam.SpaceUnit                            // 224 DIP
	reviewTitlePopoverMaxWidth  float32 = 80 * sunbeam.SpaceUnit                            // 320 DIP
	reviewTitleHoverCloseDelay          = 180 * time.Millisecond
)

// Lucide Triangle Alert, Circle Alert, and Info glyphs for title bar notices.
var (
	reviewNoticeWarningIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>`))
	reviewNoticeErrorIcon   = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" x2="12" y1="8" y2="12"/><line x1="12" x2="12.01" y1="16" y2="16"/></svg>`))
	reviewNoticeInfoIcon    = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>`))
)

type reviewHoverPopoverState struct {
	open           *ui.Signal[bool]
	pinned         bool
	hoverDismissed bool
	triggerHovered bool
	panelHovered   bool
	focusWithin    bool
	stopped        bool
	cancelClose    func()
	delay          time.Duration
}

func newReviewHoverPopoverState(delay time.Duration) *reviewHoverPopoverState {
	st := &reviewHoverPopoverState{open: ui.NewSignal(false), delay: delay}
	ui.OnCleanup(func() {
		st.stopped = true
		st.cancelTimer()
	})
	return st
}

func (st *reviewHoverPopoverState) cancelTimer() {
	if st.cancelClose != nil {
		st.cancelClose()
		st.cancelClose = nil
	}
}

func (st *reviewHoverPopoverState) keepOpen() bool {
	return st.pinned || st.triggerHovered || st.panelHovered || st.focusWithin
}

func (st *reviewHoverPopoverState) setTriggerHovered(in bool) {
	st.triggerHovered = in
	if in {
		if !st.hoverDismissed {
			st.cancelTimer()
			st.open.Set(true)
		}
		return
	}
	st.hoverDismissed = false
	st.updateClose()
}

func (st *reviewHoverPopoverState) togglePin() {
	pin := !st.pinned
	st.pinned = pin
	st.hoverDismissed = st.triggerHovered && !pin
	st.cancelTimer()
	st.open.Set(pin)
}

func (st *reviewHoverPopoverState) setPanelHovered(in bool) {
	st.panelHovered = in
	st.updateClose()
}

func (st *reviewHoverPopoverState) setFocusWithin(in bool) {
	st.focusWithin = in
	st.updateClose()
}

func (st *reviewHoverPopoverState) dismiss() {
	st.pinned = false
	st.hoverDismissed = st.triggerHovered
	st.cancelTimer()
	st.open.Set(false)
}

func (st *reviewHoverPopoverState) onOpenChanged(isOpen bool) {
	if !isOpen {
		st.pinned = false
		st.cancelTimer()
		if st.triggerHovered {
			st.hoverDismissed = true
		}
	}
}

func (st *reviewHoverPopoverState) updateClose() {
	if !st.open.Peek() || st.keepOpen() {
		st.cancelTimer()
		return
	}
	if st.cancelClose != nil || st.stopped {
		return
	}
	st.cancelClose = ui.Current().After(st.delay, func() {
		st.cancelClose = nil
		if st.stopped || st.keepOpen() {
			return
		}
		st.open.Set(false)
	})
}

func (a *app) reviewTitleBarLeft() {
	noticeSig := ui.NewMemo(func() reviewTitleNotice {
		_ = a.sig.review.Get()
		_ = a.sig.catalog.Get()
		_ = a.sig.status.Get()
		return resolveReviewTitleNotice(&a.review)
	})
	ui.Watch(func() bool { return noticeSig.Get().kind == reviewNoticeNone }, func(none, _ bool) {
		if none {
			a.review.titleNoticeOpen, a.review.titleNoticeBounds = false, ui.Rect{}
			a.notifyOverlay()
		}
	})
	ui.Row().Style(
		mygostyle.Grow(1), mygostyle.MinWidth(0), mygostyle.Height(mygostyle.Fill),
		mygostyle.Align(mygostyle.Center), mygostyle.Padding(0, 0, 0, reviewInset), mygostyle.Gap(sunbeam.SpaceTileInset),
	).Children(func() {
		ui.Show(func() bool { return noticeSig.Get().kind != reviewNoticeNone }, func() {
			a.reviewTitleBarNoticeControl(noticeSig)
		})
		a.reviewTitleBarMatchRegion()
	})
}

func (a *app) reviewTitleBarNoticeControl(noticeSig *ui.Memo[reviewTitleNotice]) {
	state := newReviewHoverPopoverState(reviewTitleHoverCloseDelay)
	trigger := reviewTitleBarNoticeTrigger(noticeSig, state.open)
	trigger.OnHover(state.setTriggerHovered).OnClick(state.togglePin)
	ui.Watch(func() bool {
		return a.sig.settingsOpen.Get() || a.sig.importOpen.Get()
	}, func(modalOpen, _ bool) {
		if modalOpen {
			state.dismiss()
		}
	})
	ui.Watch(state.open.Get, func(isOpen, _ bool) {
		a.review.titleNoticeOpen = isOpen
		state.onOpenChanged(isOpen)
		if !isOpen {
			a.review.titleNoticeBounds = ui.Rect{}
		}
		a.notifyOverlay()
	})
	a.renderReviewTitleNoticePopover(trigger, state, noticeSig)
}

func reviewTitleBarNoticeTrigger(noticeSig *ui.Memo[reviewTitleNotice], open *ui.Signal[bool]) ui.Element {
	trigger := ui.ButtonBase().Style(
		mygostyle.Width(reviewTitleNoticeButtonSize), mygostyle.Height(reviewTitleNoticeButtonSize),
		mygostyle.Radius(reviewTitleNoticeButtonSize/2), mygostyle.NoShrink(true),
		mygostyle.Align(mygostyle.Center), mygostyle.Justify(mygostyle.Center), mygostyle.Cursor(mygostyle.CursorPointer),
		mygostyle.Dynamic(func() mygostyle.Attr {
			palette := sunbeam.Colors()
			if open.Get() {
				return mygostyle.Of(mygostyle.Background(palette.FlatFaceHover), mygostyle.Pressed(mygostyle.Background(palette.FlatFacePressed)))
			}
			return mygostyle.Of(mygostyle.Hover(mygostyle.Background(palette.FlatFaceHover)), mygostyle.Pressed(mygostyle.Background(palette.FlatFacePressed)))
		}),
	).Label(func() string { return noticeSig.Get().text }).
		Description(func() string { return noticeSig.Get().text }).
		Expanded(open)
	return trigger.Children(func() {
		ui.Dynamic(func() { renderReviewNoticeGlyph(noticeSig.Get().kind) })
	})
}

func (a *app) renderReviewTitleNoticePopover(trigger ui.Element, state *reviewHoverPopoverState, noticeSig *ui.Memo[reviewTitleNotice]) {
	c := ui.Current()
	place := ui.Placement{Side: ui.SideBottom, Align: mygostyle.Start, Offset: sunbeam.SpaceTileInset}
	ui.PopoverBase(trigger, state.open, func(panel ui.Element) {
		panel.Style(
			mygostyle.Padding(reviewTitlePopoverInset), mygostyle.Gap(sunbeam.SpaceTileInset),
			mygostyle.MinWidth(reviewTitlePopoverMinWidth), mygostyle.MaxWidth(reviewTitlePopoverMaxWidth),
		).OnHover(state.setPanelHovered)
		sunbeam.PanelSurface(panel)
		panel.Style(mygostyle.Radius(sunbeam.RadiusFocus)).Children(func() {
			sunbeam.Layer(sunbeam.Raised, func() { renderReviewTitleNoticeBody(noticeSig) })
		})
		ui.Watch(panel.FocusWithin, func(in, _ bool) { state.setFocusWithin(in) })
		ui.Watch(func() ui.Rect {
			_, _ = panel.Size().Get(), c.Size().Get()
			if !state.open.Get() {
				return ui.Rect{}
			}
			return panel.Bounds()
		}, func(bounds, _ ui.Rect) {
			a.review.titleNoticeBounds = syncFloatingOverlayBounds(state.open.Peek(), bounds, a.notifyOverlay)
		})
		ui.OnCleanup(func() {
			state.setPanelHovered(false)
			state.setFocusWithin(false)
			a.review.titleNoticeBounds = ui.Rect{}
			c.After(0, a.notifyOverlay)
		})
	}, place)
}

func renderReviewTitleNoticeBody(noticeSig *ui.Memo[reviewTitleNotice]) {
	st := sunbeam.TypeBodySM
	ui.Row().Style(mygostyle.Align(mygostyle.Start), mygostyle.Gap(sunbeam.SpaceTileInset)).Children(func() {
		ui.Box().Style(mygostyle.Padding(2, 0, 0, 0), mygostyle.NoShrink(true)).Children(func() {
			ui.Dynamic(func() { renderReviewNoticeGlyph(noticeSig.Get().kind) })
		})
		ui.Text(func() string { return noticeSig.Get().text }).Style(
			mygostyle.FontSize(st.Size), mygostyle.FontWeight(st.Weight), mygostyle.LineHeight(st.LineHeight),
			mygostyle.TextColor(func() mygostyle.Color { return sunbeam.Colors().Foreground }),
			mygostyle.Grow(1), mygostyle.MinWidth(0),
		)
	})
}

func renderReviewNoticeGlyph(kind reviewNoticeKind) {
	if kind == reviewNoticeProgress {
		sunbeam.Spinner().Style(mygostyle.Width(reviewTitleNoticeIconSize), mygostyle.Height(reviewTitleNoticeIconSize)).
			PassThrough(true).AccessHidden(true)
		return
	}
	icon, tint := reviewNoticeVisual(sunbeam.Colors(), kind)
	ui.Icon(icon).Style(mygostyle.Width(reviewTitleNoticeIconSize), mygostyle.Height(reviewTitleNoticeIconSize), mygostyle.TextColor(tint)).
		PassThrough(true).AccessHidden(true)
}

func reviewNoticeVisual(p *sunbeam.Palette, kind reviewNoticeKind) (*ui.SVG, mygostyle.Color) {
	const dangerTextTint = 0.25
	switch kind {
	case reviewNoticeError:
		return reviewNoticeErrorIcon, p.Danger.Mix(p.Foreground, dangerTextTint)
	case reviewNoticeWarning:
		return reviewNoticeWarningIcon, p.AccentForeground
	default:
		return reviewNoticeInfoIcon, p.MutedForeground
	}
}

func (a *app) reviewTitleBarMatchRegion() {
	tick := reviewMinuteTick()
	ui.Row().Style(
		mygostyle.Grow(1), mygostyle.MinWidth(0), mygostyle.Height(mygostyle.Fill),
		mygostyle.Align(mygostyle.Center), mygostyle.Gap(sunbeam.SpaceTileInset),
	).DragWindow().Children(func() {
		ui.Dynamic(func() {
			_ = a.sig.review.Get()
			_ = a.sig.catalog.Get()
			_ = tick.Get()
			r := &a.review
			if r.selected.ID == "" {
				return
			}
			summary := r.summaries[r.selected.ID]
			played := reviewPlayedAgo(reviewPlayedAt(r.selected, summary))
			renderReviewTitleMatchInfo(formatReviewTitleMatchInfo(r.selected, summary, played))
		})
	})
}

func renderReviewTitleMatchInfo(info reviewTitleMatchInfo) {
	titleStyle := sunbeam.TypeLabelMD
	fg := func() mygostyle.Color { return sunbeam.Colors().Foreground }
	if info.placement != "" {
		ui.Text(info.placement).Style(
			mygostyle.FontSize(titleStyle.Size), mygostyle.FontWeight(titleStyle.Weight), mygostyle.LineHeight(titleStyle.LineHeight),
			mygostyle.TextColor(fg), mygostyle.FontFeatures("tnum"), mygostyle.SingleLine(true), mygostyle.NoShrink(true),
		).IgnoreInput(true)
	}
	if info.mapName != "" {
		ui.Text(info.mapName).Style(
			mygostyle.FontSize(titleStyle.Size), mygostyle.FontWeight(titleStyle.Weight), mygostyle.LineHeight(titleStyle.LineHeight),
			mygostyle.TextColor(fg), mygostyle.SingleLine(true), mygostyle.NoShrink(true),
		).IgnoreInput(true)
	}
	if info.meta != "" {
		reviewMuted("·").Style(mygostyle.SingleLine(true), mygostyle.NoShrink(true)).IgnoreInput(true)
		reviewMuted(info.meta).Style(mygostyle.FontFeatures("tnum"), mygostyle.SingleLine(true), mygostyle.MinWidth(0)).IgnoreInput(true)
	}
}
