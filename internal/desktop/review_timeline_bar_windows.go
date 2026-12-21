//go:build windows

package desktop

import (
	"fmt"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

const (
	timelineControlButtonSize float32 = 7 * sunbeam.SpaceUnit   // 28 DIP compact round control
	timelineControlIconSize   float32 = 3.5 * sunbeam.SpaceUnit // 14 DIP
	timelineRulerHeight       float32 = 5 * sunbeam.SpaceUnit   // 20 DIP
	timelineCompactLaneHeight float32 = 7 * sunbeam.SpaceUnit   // 28 DIP
	timelineZoneLaneHeight    float32 = 6.5 * sunbeam.SpaceUnit // 26 DIP
	timelineEventLaneHeight   float32 = 8 * sunbeam.SpaceUnit   // 32 DIP
	timelineHeaderWidth       float32 = 22 * sunbeam.SpaceUnit  // 88 DIP
	timelineTrackPadX         float32 = 2.5 * sunbeam.SpaceUnit // 10 DIP
	timelineClusterHitRadius  float32 = 3.5 * sunbeam.SpaceUnit // 14 DIP
)

// Lucide Play, Pause, Skip Back, Skip Forward, and Layers icons for the timeline dock.
var (
	timelinePlayIcon   = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="6 3 20 12 6 21 6 3"/></svg>`))
	timelinePauseIcon  = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/></svg>`))
	timelinePrevIcon   = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="19 20 9 12 19 4 19 20"/><line x1="5" x2="5" y1="19" y2="5"/></svg>`))
	timelineNextIcon   = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 4 15 12 5 20 5 4"/><line x1="19" x2="19" y1="5" y2="19"/></svg>`))
	timelineTracksIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/></svg>`))
)

type reviewTimelineProps struct {
	Duration   time.Duration
	Position   time.Duration
	Phases     []timelineSpan
	Markers    []timelineMarker
	Seek       func(time.Duration)
	Jump       func(string)
	TogglePlay func(time.Time)
	Playing    bool
	Ready      bool
	Busy       bool
	ClockBadge string
}

type timelineLayout struct {
	headerWidth float32
	trackLeft   float32
	trackWidth  float32
	rulerH      float32
	zonesY      float32
	zonesH      float32
	eventsY     float32
	eventsH     float32
	totalH      float32
}

type timelineIconBtnSpec struct {
	icon     *ui.SVG
	label    string
	disabled bool
}

type timelineBtnVisual struct {
	disabled bool
	active   bool
}

type timelineInputArgs struct {
	canvas   ui.Element
	layout   timelineLayout
	clusters []timelineCluster
	props    reviewTimelineProps
}

func reviewTimelineBar(c *ui.Context, state *reviewTimelineState, props reviewTimelineProps) ui.Element {
	if props.Duration <= 0 {
		state.closePopover()
		return ui.Element{}
	}
	return ui.Column(c).FillWidth().Gap(sunbeam.SpaceUnit).Shrink(0).
		Role(ui.RoleGroup).Label(locales.GameTimeline()).Children(func() {
		reviewTimelineTransport(c, state, props)
		reviewTimelineCanvas(c, state, props)
	})
}

func reviewTimelineTransport(c *ui.Context, state *reviewTimelineState, props reviewTimelineProps) {
	pos := state.displayPosition(props.Position, props.Duration, c.Now())
	prevMarker, hasPrev := prevTimelineMarker(props.Markers, pos)
	nextMarker, hasNext := nextTimelineMarker(props.Markers, pos)
	canEdit := props.Ready && !props.Busy

	ui.Row(c).FillWidth().AlignItems(ui.Center).Gap(sunbeam.SpaceUnit).Children(func() {
		reviewTimelinePlayButton(c, props, canEdit)
		if reviewTimelineIconButton(c, timelineIconBtnSpec{timelinePrevIcon, "Previous event", !canEdit || !hasPrev}) {
			jumpToTimelineMarker(props, prevMarker)
		}
		if reviewTimelineIconButton(c, timelineIconBtnSpec{timelineNextIcon, "Next event", !canEdit || !hasNext}) {
			jumpToTimelineMarker(props, nextMarker)
		}
		reviewTimelineReadout(c, pos, props.Duration)
		ui.Spacer(c).Grow(1)
		reviewTimelineTransportRight(c, state, props)
	})
}

func reviewTimelinePlayButton(c *ui.Context, props reviewTimelineProps, canEdit bool) {
	icon, label := timelinePlayIcon, locales.Play()
	if props.Playing {
		icon, label = timelinePauseIcon, locales.Pause()
	}
	spec := timelineIconBtnSpec{icon: icon, label: label, disabled: !canEdit || props.TogglePlay == nil}
	if reviewTimelineIconButton(c, spec) {
		props.TogglePlay(c.Now())
	}
}

func reviewTimelineTransportRight(c *ui.Context, state *reviewTimelineState, props reviewTimelineProps) {
	if props.ClockBadge != "" {
		sunbeam.Badge(c, props.ClockBadge)
	} else if len(props.Markers) > 0 {
		sunbeam.Badge(c, fmt.Sprintf("%d events", len(props.Markers)))
	}
	reviewTimelineExpandButton(c, state)
}

func reviewTimelineIconButton(c *ui.Context, spec timelineIconBtnSpec) bool {
	btn := ui.ButtonBase(c).Size(timelineControlButtonSize, timelineControlButtonSize).
		Radius(timelineControlButtonSize / 2).Shrink(0).Center().
		Label(spec.label).Disabled(spec.disabled).Cursor(ui.CursorPointer)
	styleTimelineControlButton(btn, sunbeam.Colors(c), timelineBtnVisual{disabled: spec.disabled})
	sunbeam.Tooltip(btn, spec.label).Children(func() {
		ui.Icon(c, spec.icon).Size(timelineControlIconSize, timelineControlIconSize).
			PassThrough().AccessHidden(true)
	})
	return btn.Clicked() && !spec.disabled
}

func reviewTimelineExpandButton(c *ui.Context, state *reviewTimelineState) {
	label := "Tracks"
	if state.expanded {
		label = "Compact"
	}
	btn := ui.ButtonBase(c).Height(timelineControlButtonSize).
		Radius(timelineControlButtonSize / 2).PaddingX(sunbeam.SpaceTileInset).
		Shrink(0).Row().AlignItems(ui.Center).Gap(sunbeam.SpaceUnit).
		Cursor(ui.CursorPointer).Label(label)
	styleTimelineControlButton(btn, sunbeam.Colors(c), timelineBtnVisual{active: state.expanded})
	btn.Children(func() {
		ui.Icon(c, timelineTracksIcon).Size(timelineControlIconSize, timelineControlIconSize).
			PassThrough().AccessHidden(true)
		ui.Text(c, label).SingleLine().FontSize(sunbeam.TypeCaption.Size).
			FontWeight(sunbeam.TypeLabelMD.Weight).PassThrough()
	})
	if btn.Clicked() {
		state.expanded = !state.expanded
		state.closePopover()
	}
}

func styleTimelineControlButton(btn ui.Element, p *sunbeam.Palette, visual timelineBtnVisual) {
	switch {
	case visual.disabled:
		btn.Opacity(0.4).TextColor(p.MutedForeground)
	case btn.Pressed():
		btn.Background(p.FlatFacePressed).TextColor(p.Foreground)
	case btn.Hovered():
		btn.Background(p.FlatFaceHover).TextColor(p.Foreground)
	case visual.active:
		btn.Background(p.FlatFace).TextColor(p.Foreground)
	default:
		btn.TextColor(p.MutedForeground)
	}
}

func computeTimelineLayout(totalWidth float32, expanded bool) timelineLayout {
	layout := timelineLayout{rulerH: timelineRulerHeight}
	if expanded {
		layout.headerWidth = timelineHeaderWidth
		layout.zonesY = layout.rulerH
		layout.zonesH = timelineZoneLaneHeight
		layout.eventsY = layout.zonesY + layout.zonesH
		layout.eventsH = timelineEventLaneHeight
		layout.totalH = layout.eventsY + layout.eventsH
	} else {
		layout.eventsY = layout.rulerH
		layout.eventsH = timelineCompactLaneHeight
		layout.totalH = layout.eventsY + layout.eventsH
	}
	layout.trackLeft = layout.headerWidth + timelineTrackPadX
	layout.trackWidth = max(1, totalWidth-layout.trackLeft-timelineTrackPadX)
	return layout
}

func reviewTimelineCanvas(c *ui.Context, state *reviewTimelineState, props reviewTimelineProps) {
	p := sunbeam.Colors(c)
	layout := computeTimelineLayout(state.canvasWidth, state.expanded)
	canvas := ui.Box(c).FillWidth().Height(layout.totalH).Radius(sunbeam.RadiusLG).
		Background(p.ArtStrip).Border(sunbeam.SpaceHairline, p.Border).Cursor(ui.CursorPointer)
	if w := canvas.Bounds().W; w > 0 && w != state.canvasWidth {
		state.canvasWidth = w
		layout = computeTimelineLayout(w, state.expanded)
	}
	clusters := buildTimelineClusters(props.Markers, props.Duration, layout.trackWidth)
	hoveredIdx := handleTimelineCanvasInput(c, state, timelineInputArgs{canvas, layout, clusters, props})
	position := state.displayPosition(props.Position, props.Duration, c.Now())
	if !state.scrubHoldUntil.IsZero() {
		if remaining := state.scrubHoldUntil.Sub(c.Now()); remaining > 0 {
			c.After(min(remaining, timelineScrubSeekGap))
		}
	}
	canvas.Draw(func(pt *ui.Painter, r ui.Rect) {
		drawTimelineCanvas(pt, r, timelineDrawArgs{p, layout, props, position, clusters, hoveredIdx, state})
	})
	renderTimelinePopover(c, state, timelinePopoverArgs{canvas, layout, clusters, props})
}

func handleTimelineCanvasInput(c *ui.Context, state *reviewTimelineState, in timelineInputArgs) int {
	px, py, over := in.canvas.PointerPosition()
	hoveredIdx := -1
	inEvents := py >= in.layout.eventsY && py <= in.layout.eventsY+in.layout.eventsH
	if over && inEvents && px >= in.layout.trackLeft-timelineClusterHitRadius {
		hoveredIdx = findNearestCluster(in.clusters, px-in.layout.trackLeft, timelineClusterHitRadius)
	}
	canSeek := in.props.Ready && !in.props.Busy && in.props.Seek != nil
	now := c.Now()
	if in.canvas.Pressed() && (state.scrubbing || px >= in.layout.headerWidth) {
		if !state.scrubbing && in.canvas.Clicked() && hoveredIdx >= 0 && len(in.clusters[hoveredIdx].Markers) > 1 {
			state.pinCluster(in.clusters[hoveredIdx], in.layout.trackLeft+in.clusters[hoveredIdx].X)
		} else if canSeek {
			state.closePopover()
			target := timelineTimeForX(px-in.layout.trackLeft, in.layout.trackWidth, in.props.Duration)
			state.updateScrub(now, target, in.props)
		}
	} else {
		state.finishScrub(now, in.props)
	}
	if !state.scrubbing && hoveredIdx >= 0 {
		state.hoverCluster(in.clusters[hoveredIdx], in.layout.trackLeft+in.clusters[hoveredIdx].X)
	} else if !state.scrubbing && !state.pinned {
		state.noteHoverOut(c)
	}
	return hoveredIdx
}

func reviewTimelineReadout(c *ui.Context, position, duration time.Duration) {
	palette := sunbeam.Colors(c)
	style := sunbeam.TypeCaption
	ui.RichText(c,
		ui.Span{Text: reviewTimelineClock(position), Weight: sunbeam.TypeLabelMD.Weight},
		ui.Span{Text: " / " + reviewTimelineClock(duration), Color: palette.MutedForeground},
	).SingleLine().FontFeatures("tnum").FontSize(style.Size).
		LineHeight(style.LineHeight).TextColor(palette.Foreground).MarginLeft(sunbeam.SpaceUnit)
}

func reviewTimelineClock(value time.Duration) string {
	seconds := int64(value / time.Second)
	if seconds >= 3600 {
		return fmt.Sprintf("%02d:%02d:%02d", seconds/3600, seconds/60%60, seconds%60)
	}
	return fmt.Sprintf("%02d:%02d", seconds/60, seconds%60)
}
