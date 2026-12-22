//go:build windows

package desktop

import (
	"fmt"
	"strings"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	mygostyle "github.com/egoist/mygo/style"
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

type reviewRecorderStatusAppearance struct {
	label string
	color mygostyle.Color
}

func (a *app) reviewRecorderStatusControl() {
	stateSig := ui.NewMemo(func() string {
		_ = a.sig.status.Get()
		return a.auto.State
	})
	state := newReviewHoverPopoverState(reviewRecorderHoverCloseDelay)
	trigger := reviewRecorderStatusTrigger(stateSig)
	trigger.Expanded(state.open).OnHover(state.setTriggerHovered).OnClick(state.togglePin)
	ui.Watch(func() bool {
		return a.sig.settingsOpen.Get() || a.sig.importOpen.Get()
	}, func(modalOpen, _ bool) {
		if modalOpen {
			state.dismiss()
		}
	})
	ui.Watch(state.open.Get, func(isOpen, _ bool) {
		a.review.recorderStatusOpen = isOpen
		state.onOpenChanged(isOpen)
		if !isOpen {
			a.review.recorderStatusBounds = ui.Rect{}
		}
		a.notifyOverlay()
	})
	a.renderReviewRecorderPopover(trigger, state)
}

func (a *app) renderReviewRecorderPopover(trigger ui.Element, state *reviewHoverPopoverState) {
	c := ui.Current()
	place := ui.Placement{Side: ui.SideTop, Align: mygostyle.End, Offset: sunbeam.SpaceTileInset}
	ui.PopoverBase(trigger, state.open, func(panel ui.Element) {
		panel.Style(
			mygostyle.Padding(reviewRecorderPanelInset), mygostyle.Gap(sunbeam.SpaceTileInset),
			mygostyle.MinWidth(reviewRecorderPanelMinWidth), mygostyle.MaxWidth(reviewRecorderPanelMaxWidth),
		).OnHover(state.setPanelHovered)
		sunbeam.PanelSurface(panel)
		panel.Style(mygostyle.Radius(sunbeam.RadiusFocus)).Children(func() {
			sunbeam.Layer(sunbeam.Raised, a.renderRecorderPopoverBody)
		})
		ui.Watch(panel.FocusWithin, func(in, _ bool) { state.setFocusWithin(in) })
		ui.Watch(func() ui.Rect {
			_, _ = panel.Size().Get(), c.Size().Get()
			if !state.open.Get() {
				return ui.Rect{}
			}
			return panel.Bounds()
		}, func(bounds, _ ui.Rect) {
			a.review.recorderStatusBounds = syncFloatingOverlayBounds(state.open.Peek(), bounds, a.notifyOverlay)
		})
		ui.OnCleanup(func() {
			state.setPanelHovered(false)
			state.setFocusWithin(false)
			a.review.recorderStatusBounds = ui.Rect{}
			c.After(0, a.notifyOverlay)
		})
	}, place)
}

func (a *app) renderRecorderPopoverBody() {
	st := sunbeam.TypeLabelMD
	ui.Text("Status").Style(mygostyle.FontSize(st.Size), mygostyle.FontWeight(st.Weight))
	ui.Dynamic(func() {
		_ = a.sig.status.Get()
		renderRecorderRows(recorderStatusRows(a.heading, a.auto))
		if note, danger := recorderStatusNote(a.heading, a.detail, a.auto); note != "" {
			color := func() mygostyle.Color {
				p := sunbeam.Colors()
				if danger {
					return p.Danger.Mix(p.Foreground, 0.25)
				}
				return p.MutedForeground
			}
			reviewMuted(note).Style(mygostyle.TextColor(color))
		}
	})
	sunbeam.Divider().PassThrough(true)
	ui.Dynamic(func() {
		_ = a.sig.status.Get()
		renderRecorderRows(recorderEncodingRows(a.currentCaptureSettings()))
	})
}

func reviewRecorderStatusTrigger(stateSig *ui.Memo[string]) ui.Element {
	label := func() string { return reviewRecorderAppearance(sunbeam.Colors(), stateSig.Get()).label }
	color := func() mygostyle.Color { return reviewRecorderAppearance(sunbeam.Colors(), stateSig.Get()).color }
	trigger := ui.ButtonBase().Style(
		mygostyle.Width(reviewRecorderTriggerWidth), mygostyle.Height(reviewRecorderTriggerHeight),
		mygostyle.NoShrink(true), mygostyle.Radius(reviewRecorderTriggerHeight/2),
		mygostyle.Padding(0, reviewRecorderTriggerPaddingX, 0, 0),
		mygostyle.Align(mygostyle.Center), mygostyle.Justify(mygostyle.End), mygostyle.Cursor(mygostyle.CursorPointer),
	).Label(label)
	return trigger.Children(func() {
		sunbeam.Badge(label).Style(
			mygostyle.PaddingLeft(reviewRecorderTriggerPaddingX+reviewRecorderIconSize+reviewRecorderIconGap),
			mygostyle.TextColor(color),
		).IgnoreInput(true).AccessHidden(true).Children(func() {
			ui.Column().Style(
				mygostyle.Position(mygostyle.Absolute), mygostyle.InsetStart(reviewRecorderTriggerPaddingX),
				mygostyle.Top(0), mygostyle.Bottom(0), mygostyle.Align(mygostyle.Center), mygostyle.Justify(mygostyle.Center),
			).Children(func() {
				ui.Icon(reviewRecorderIcon).Style(mygostyle.Width(reviewRecorderIconSize), mygostyle.Height(reviewRecorderIconSize))
			})
		})
	})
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

type recorderStatusRow struct {
	label string
	value string
}

func renderRecorderRows(rows []recorderStatusRow) {
	st := sunbeam.TypeBodySM
	fg := func() mygostyle.Color { return sunbeam.Colors().Foreground }
	ui.Column().Style(mygostyle.Width(mygostyle.Fill), mygostyle.Gap(sunbeam.SpaceUnit)).Children(func() {
		for _, row := range rows {
			ui.Row().Style(mygostyle.Width(mygostyle.Fill), mygostyle.Align(mygostyle.Center), mygostyle.Gap(sunbeam.SpaceCardInsetSM)).Children(func() {
				reviewMuted(row.label).Style(mygostyle.SingleLine(true), mygostyle.NoShrink(true))
				ui.Spacer().Style(mygostyle.Grow(1))
				ui.Text(row.value).Style(
					mygostyle.FontSize(st.Size), mygostyle.FontWeight(st.Weight), mygostyle.LineHeight(st.LineHeight),
					mygostyle.TextColor(fg), mygostyle.FontFeatures("tnum"), mygostyle.SingleLine(true), mygostyle.NoShrink(true),
				)
			})
		}
	})
}

func recorderStatusRows(heading string, status autorecord.Status) []recorderStatusRow {
	return []recorderStatusRow{
		{label: "Recorder", value: formatRecorderStatusLabel(heading, status)},
		{label: "Game", value: formatGameStatusLabel(status)},
	}
}

func formatRecorderStatusLabel(heading string, status autorecord.Status) string {
	switch {
	case heading == locales.RecorderUnavailable():
		return locales.RecordingUnavailable()
	case status.State == "error":
		return "Error"
	case status.State == "recording" && status.Match:
		return "Recording · Match"
	case status.State == "recording":
		return "Recording · Lobby"
	case status.State == "saved":
		return "Saved"
	case heading == locales.RecorderConnecting():
		return locales.RecorderConnecting()
	default:
		return "Waiting"
	}
}

func formatGameStatusLabel(status autorecord.Status) string {
	switch status.Game {
	case autorecord.GameInMatch:
		return formatGameMatchLabel(status)
	case autorecord.GameLobby:
		return "Lobby"
	case autorecord.GameMinimized:
		return "Minimized"
	default:
		return "Not running"
	}
}

func formatGameMatchLabel(status autorecord.Status) string {
	parts := []string{"In match"}
	if m := strings.TrimSpace(status.Map); m != "" {
		name := reviewMapName(m)
		if name == locales.UnknownMap() {
			name = m
		}
		parts = append(parts, name)
	}
	if mode := strings.TrimSpace(status.Mode); mode != "" {
		parts = append(parts, mode)
	}
	return strings.Join(parts, " · ")
}

func recorderStatusNote(heading, detail string, status autorecord.Status) (string, bool) {
	if status.State == "error" && status.Detail != "" {
		return status.Detail, true
	}
	if heading == locales.RecorderUnavailable() && detail != "" {
		return detail, true
	}
	if status.AudioWarn {
		return "Game audio was interrupted", false
	}
	return "", false
}

func recorderEncodingRows(settings autorecord.CaptureSettings) []recorderStatusRow {
	size := strings.Replace(settings.Size, "x", " × ", 1)
	return []recorderStatusRow{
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
