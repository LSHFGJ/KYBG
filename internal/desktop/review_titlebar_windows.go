//go:build windows

package desktop

import (
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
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

type reviewTitleNoticeState struct {
	open           bool
	pinned         bool
	hoverDismissed bool
	hoverOutAt     time.Time
}

type reviewTitlePopoverProps struct {
	trigger ui.Element
	open    *bool
	notice  reviewTitleNotice
}

func (a *app) reviewTitleBarLeft(c *ui.Context) {
	r := &a.review
	notice := resolveReviewTitleNotice(r)
	if notice.kind == reviewNoticeNone {
		r.titleNoticeOpen = false
		r.titleNoticeBounds = ui.Rect{}
	}
	ui.Row(c).Grow(1).MinWidth(0).FillHeight().AlignItems(ui.Center).
		PaddingLeft(reviewInset).Gap(sunbeam.SpaceTileInset).Children(func() {
		if notice.kind != reviewNoticeNone {
			a.reviewTitleBarNoticeControl(c, notice)
		}
		a.reviewTitleBarMatchRegion(c)
	})
}

func (a *app) reviewTitleBarNoticeControl(c *ui.Context, notice reviewTitleNotice) {
	trigger := reviewTitleBarNoticeTrigger(c, notice)
	state := ui.Local(trigger, "reviewTitleNotice", func() reviewTitleNoticeState {
		return reviewTitleNoticeState{}
	})
	hovered := trigger.Hovered()
	state.updateTrigger(hovered, trigger.Clicked())
	trigger.Expanded(state.open)
	if state.open && !trigger.Pressed() {
		trigger.Background(sunbeam.Colors(c).FlatFaceHover)
	}
	panel := renderReviewTitleNoticePopover(c, reviewTitlePopoverProps{trigger, &state.open, notice})
	if panel.Dismissed() || a.review.settingsOpen || a.review.importOpen || a.review.alignmentOpen {
		*state = reviewTitleNoticeState{hoverDismissed: hovered}
		a.review.titleNoticeOpen = false
		a.review.titleNoticeBounds = ui.Rect{}
		return
	}
	a.review.titleNoticeOpen = state.open
	a.review.titleNoticeBounds = syncFloatingOverlayBounds(c, state.open, panel.Bounds())
	state.updateHover(c, hovered || panel.Hovered() || panel.FocusWithin())
}

func reviewTitleBarNoticeTrigger(c *ui.Context, notice reviewTitleNotice) ui.Element {
	palette := sunbeam.Colors(c)
	trigger := ui.ButtonBase(c).
		Size(reviewTitleNoticeButtonSize, reviewTitleNoticeButtonSize).
		Radius(reviewTitleNoticeButtonSize / 2).
		Shrink(0).Center().Cursor(ui.CursorPointer).
		Label(notice.text).Description(notice.text)
	switch {
	case trigger.Pressed():
		trigger.Background(palette.FlatFacePressed)
	case trigger.Hovered():
		trigger.Background(palette.FlatFaceHover)
	}
	return trigger.Children(func() {
		renderReviewNoticeGlyph(c, notice.kind)
	})
}

func renderReviewTitleNoticePopover(c *ui.Context, props reviewTitlePopoverProps) ui.Element {
	return ui.PopoverBase(c, props.trigger, props.open, func(panel ui.Element) {
		panel.AttachTo(props.trigger, ui.AnchorBottomStart, ui.AnchorTopStart).
			Margin(sunbeam.SpaceTileInset, 0, 0, 0).
			Padding(reviewTitlePopoverInset).Gap(sunbeam.SpaceTileInset).
			MinWidth(reviewTitlePopoverMinWidth).MaxWidth(reviewTitlePopoverMaxWidth)
		sunbeam.PanelSurface(c, panel)
		panel.Radius(sunbeam.RadiusFocus).Children(func() {
			sunbeam.Layer(sunbeam.Raised, func() {
				ui.Row(c).AlignItems(ui.Start).Gap(sunbeam.SpaceTileInset).Children(func() {
					ui.Box(c).PaddingTop(2).Shrink(0).Children(func() {
						renderReviewNoticeGlyph(c, props.notice.kind)
					})
					style := sunbeam.TypeBodySM
					ui.Text(c, props.notice.text).FontSize(style.Size).FontWeight(style.Weight).
						LineHeight(style.LineHeight).TextColor(sunbeam.Colors(c).Foreground).
						Grow(1).MinWidth(0)
				})
			})
		})
	})
}

func renderReviewNoticeGlyph(c *ui.Context, kind reviewNoticeKind) {
	if kind == reviewNoticeProgress {
		sunbeam.Spinner(c).Size(reviewTitleNoticeIconSize, reviewTitleNoticeIconSize).
			PassThrough().AccessHidden(true)
		return
	}
	icon, tint := reviewNoticeVisual(sunbeam.Colors(c), kind)
	ui.Icon(c, icon).Size(reviewTitleNoticeIconSize, reviewTitleNoticeIconSize).
		TextColor(tint).PassThrough().AccessHidden(true)
}

func reviewNoticeVisual(p *sunbeam.Palette, kind reviewNoticeKind) (*ui.SVG, ui.Color) {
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

func (s *reviewTitleNoticeState) updateTrigger(hovered, clicked bool) {
	if clicked {
		pin := !s.pinned
		*s = reviewTitleNoticeState{
			open:           pin,
			pinned:         pin,
			hoverDismissed: hovered && s.pinned,
		}
	} else if !hovered {
		s.hoverDismissed = false
	} else if !s.hoverDismissed {
		s.open = true
	}
}

func (s *reviewTitleNoticeState) updateHover(c *ui.Context, keepOpen bool) {
	if !s.open || s.pinned || keepOpen {
		s.hoverOutAt = time.Time{}
		return
	}
	now := c.Now()
	if s.hoverOutAt.IsZero() {
		s.hoverOutAt = now
	}
	remaining := reviewTitleHoverCloseDelay - now.Sub(s.hoverOutAt)
	if remaining <= 0 {
		s.open = false
		s.hoverOutAt = time.Time{}
		c.Invalidate()
		return
	}
	c.After(remaining)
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
			LineHeight(titleStyle.LineHeight).TextColor(colors.Foreground).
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
