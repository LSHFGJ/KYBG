//go:build windows

package desktop

import (
	"fmt"
	"strings"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

const (
	reviewRecorderTriggerWidth    float32 = 27 * sunbeam.SpaceUnit // 108 DIP
	reviewRecorderTriggerHeight   float32 = 10 * sunbeam.SpaceUnit // 40 DIP (Sunbeam controlHeight)
	reviewRecorderIconSize        float32 = 3 * sunbeam.SpaceUnit
	reviewRecorderIconGap         float32 = sunbeam.SpaceUnit
	reviewRecorderTriggerPaddingX float32 = 2 * sunbeam.SpaceUnit
	reviewRecorderPanelInset      float32 = sunbeam.SpaceCardInsetSM - sunbeam.SpaceTileInset // 16 DIP
	reviewRecorderPanelMinWidth   float32 = 60 * sunbeam.SpaceUnit                            // 240 DIP
	reviewRecorderPanelMaxWidth   float32 = 80 * sunbeam.SpaceUnit                            // 320 DIP
	reviewRecorderHoverCloseDelay         = 180 * time.Millisecond
)

// Lucide Circle Dot, used as the recording mark in the status badge.
var reviewRecorderIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="1"/></svg>`))

type reviewRecorderStatusState struct {
	open           bool
	pinned         bool
	hoverDismissed bool
	hoverOutAt     time.Time
}

type reviewRecorderStatusAppearance struct {
	label string
	color ui.Color
}

func (a *app) reviewRecorderStatusControl(c *ui.Context) {
	appearance := reviewRecorderAppearance(sunbeam.Colors(c), a.auto.State)
	trigger := reviewRecorderStatusTrigger(c, appearance)
	state := ui.Local(trigger, "reviewRecorderStatus", func() reviewRecorderStatusState {
		return reviewRecorderStatusState{}
	})
	hovered := trigger.Hovered()
	state.updateTrigger(hovered, trigger.Clicked())
	trigger.Expanded(state.open)

	panel := ui.PopoverBase(c, trigger, &state.open, func(panel ui.Element) {
		panel.AttachTo(trigger, ui.AnchorTopEnd, ui.AnchorBottomEnd).
			Margin(0, 0, sunbeam.SpaceTileInset, 0).
			Padding(reviewRecorderPanelInset).Gap(sunbeam.SpaceTileInset).
			MinWidth(reviewRecorderPanelMinWidth).MaxWidth(reviewRecorderPanelMaxWidth)
		sunbeam.PanelSurface(c, panel)
		panel.Radius(sunbeam.RadiusFocus).Children(func() {
			sunbeam.Layer(sunbeam.Raised, func() {
				style := sunbeam.TypeLabelMD
				ui.Text(c, a.heading).FontSize(style.Size).FontWeight(style.Weight)
				reviewMuted(c, a.detail)
				reviewMuted(c, automaticMessage(a.auto))
				sunbeam.Divider(c).PassThrough()
				renderRecorderEncodingSection(c, a.currentCaptureSettings())
			})
		})
	})
	if panel.Dismissed() || a.review.settingsOpen || a.review.importOpen || a.review.alignmentOpen {
		*state = reviewRecorderStatusState{hoverDismissed: hovered}
		a.review.recorderStatusOpen = false
		a.review.recorderStatusBounds = ui.Rect{}
		return
	}
	a.review.recorderStatusOpen = state.open
	a.review.recorderStatusBounds = syncFloatingOverlayBounds(c, state.open, panel.Bounds())
	state.updateHover(c, hovered || panel.Hovered() || panel.FocusWithin())
}

func reviewRecorderStatusTrigger(c *ui.Context, appearance reviewRecorderStatusAppearance) ui.Element {
	trigger := ui.ButtonBase(c).
		Size(reviewRecorderTriggerWidth, reviewRecorderTriggerHeight).
		Shrink(0).Radius(reviewRecorderTriggerHeight / 2).
		PaddingRight(reviewRecorderTriggerPaddingX).
		AlignItems(ui.Center).Justify(ui.End).
		Cursor(ui.CursorPointer).Label(appearance.label)
	return trigger.Children(func() {
		sunbeam.Badge(c, appearance.label).
			PaddingLeft(reviewRecorderTriggerPaddingX + reviewRecorderIconSize + reviewRecorderIconGap).
			TextColor(appearance.color).
			IgnoreInput(true).AccessHidden(true).Children(func() {
			ui.Column(c).Absolute().Start(reviewRecorderTriggerPaddingX).Top(0).Bottom(0).Center().Children(func() {
				ui.Icon(c, reviewRecorderIcon).Size(reviewRecorderIconSize, reviewRecorderIconSize)
			})
		})
	})
}

func (s *reviewRecorderStatusState) updateTrigger(hovered, clicked bool) {
	if clicked {
		pin := !s.pinned
		*s = reviewRecorderStatusState{
			open: pin, pinned: pin,
			hoverDismissed: hovered && s.pinned,
		}
	} else if !hovered {
		s.hoverDismissed = false
	} else if !s.hoverDismissed {
		s.open = true
	}
}

func (s *reviewRecorderStatusState) updateHover(c *ui.Context, keepOpen bool) {
	if !s.open || s.pinned || keepOpen {
		s.hoverOutAt = time.Time{}
		return
	}
	now := c.Now()
	if s.hoverOutAt.IsZero() {
		s.hoverOutAt = now
	}
	remaining := reviewRecorderHoverCloseDelay - now.Sub(s.hoverOutAt)
	if remaining <= 0 {
		s.open = false
		s.hoverOutAt = time.Time{}
		c.Invalidate()
		return
	}
	c.After(remaining)
}

func reviewRecorderAppearance(p *sunbeam.Palette, state string) reviewRecorderStatusAppearance {
	// Tint the semantic colors toward foreground for small text on the dark Badge fill.
	const (
		recordingTextTint = 0.35
		readyTextTint     = 0.20
	)
	switch state {
	case "recording":
		return reviewRecorderStatusAppearance{
			label: locales.RecordingActive(),
			color: p.Danger.Mix(p.Foreground, recordingTextTint),
		}
	case "error":
		return reviewRecorderStatusAppearance{
			label: locales.RecordingUnavailable(),
			color: p.MutedForeground,
		}
	default:
		return reviewRecorderStatusAppearance{
			label: locales.RecordingReady(),
			color: p.Success.Mix(p.Foreground, readyTextTint),
		}
	}
}

type recorderEncodingRow struct {
	label string
	value string
}

func renderRecorderEncodingSection(c *ui.Context, settings autorecord.CaptureSettings) {
	style := sunbeam.TypeBodySM
	fg := sunbeam.Colors(c).Foreground
	ui.Column(c).FillWidth().Gap(sunbeam.SpaceUnit).Children(func() {
		for _, row := range recorderEncodingRows(settings) {
			ui.Row(c).FillWidth().AlignItems(ui.Center).Gap(sunbeam.SpaceCardInsetSM).Children(func() {
				reviewMuted(c, row.label).SingleLine().Shrink(0)
				ui.Spacer(c).Grow(1)
				ui.Text(c, row.value).FontSize(style.Size).FontWeight(style.Weight).
					LineHeight(style.LineHeight).TextColor(fg).
					FontFeatures("tnum").SingleLine().Shrink(0)
			})
		}
	})
}

func recorderEncodingRows(settings autorecord.CaptureSettings) []recorderEncodingRow {
	size := strings.Replace(settings.Size, "x", " × ", 1)
	return []recorderEncodingRow{
		{label: "Video", value: "HEVC (NVENC)"},
		{label: locales.RecordingResolution(), value: size},
		{label: "Frame rate", value: fmt.Sprintf("%d fps", settings.FPS)},
		{label: locales.RecordingBitrate(), value: locales.RecordingBitrateValue(int(settings.BitrateMbps)) + " · VBR"},
		{label: locales.RecordingColor(), value: recorderColorSummary(settings.Color)},
		{label: "Audio", value: "AAC · 160 kbps · 48 kHz"},
	}
}

func recorderColorSummary(color autorecord.RecordingColor) string {
	switch color {
	case autorecord.ColorHDR:
		return locales.RecordingHDR() + " · P010 (10-bit)"
	case autorecord.ColorAuto:
		return locales.RecordingAuto()
	default:
		return locales.RecordingSDR() + " · NV12 (8-bit)"
	}
}
