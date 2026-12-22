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
	timelineRulerHeight       float32 = 5.5 * sunbeam.SpaceUnit // 22 DIP unified zone+time ruler
	timelineSoloLaneHeight    float32 = 7 * sunbeam.SpaceUnit   // 28 DIP
	timelineTeamLaneHeight    float32 = 6.5 * sunbeam.SpaceUnit // 26 DIP per squadmate
	timelineTrackPadX         float32 = 2.5 * sunbeam.SpaceUnit // 10 DIP
	timelineClusterHitRadius  float32 = 3.5 * sunbeam.SpaceUnit // 14 DIP
)

// Lucide Play, Pause, Skip Back, Skip Forward icons for the timeline dock.
var (
	timelinePlayIcon  = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="6 3 20 12 6 21 6 3"/></svg>`))
	timelinePauseIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="14" y="4" width="4" height="16" rx="1"/><rect x="6" y="4" width="4" height="16" rx="1"/></svg>`))
	timelinePrevIcon  = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="19 20 9 12 19 4 19 20"/><line x1="5" x2="5" y1="19" y2="5"/></svg>`))
	timelineNextIcon  = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="5 4 15 12 5 20 5 4"/><line x1="19" x2="19" y1="5" y2="19"/></svg>`))
)

type reviewTimelineProps struct {
	Duration   time.Duration
	Position   time.Duration
	Phases     []timelineSpan
	Markers    []timelineMarker
	TeamLanes  []timelineLane
	Seek       func(time.Duration)
	Jump       func(string)
	TogglePlay func(time.Time)
	Playing    bool
	Ready      bool
	Busy       bool
	ClockBadge string
}

type timelineLayout struct {
	trackLeft  float32
	trackWidth float32
	rulerH     float32
	laneY      float32
	laneH      float32
	laneCount  int
	totalH     float32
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
	canvas       ui.Element
	layout       timelineLayout
	laneClusters [][]timelineCluster
	props        reviewTimelineProps
}

type timelineHoverHit struct {
	lane    int
	cluster int
}

func reviewTimelineBar(c *ui.Context, state *reviewTimelineState, props reviewTimelineProps) ui.Element {
	if props.Duration <= 0 {
		state.closePopover()
		return ui.Element{}
	}
	if state.teamMode && len(props.TeamLanes) <= 1 {
		state.teamMode = false
	}
	return ui.Column(c).FillWidth().Gap(sunbeam.SpaceUnit).Shrink(0).
		Role(ui.RoleGroup).Label(locales.GameTimeline()).Children(func() {
		reviewTimelineTransport(c, state, props)
		reviewTimelineCanvas(c, state, props)
	})
}

func reviewTimelineTransport(c *ui.Context, state *reviewTimelineState, props reviewTimelineProps) {
	pos := state.displayPosition(props.Position, props.Duration, c.Now())
	navMarkers := activeTimelineMarkers(state.teamMode, props)
	prevMarker, hasPrev := prevTimelineMarker(navMarkers, pos)
	nextMarker, hasNext := nextTimelineMarker(navMarkers, pos)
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

func activeTimelineMarkers(teamMode bool, props reviewTimelineProps) []timelineMarker {
	if teamMode && len(props.TeamLanes) > 1 {
		return mergeLaneMarkers(props.TeamLanes)
	}
	return props.Markers
}

func activeTimelineLanes(teamMode bool, props reviewTimelineProps) []timelineLane {
	if teamMode && len(props.TeamLanes) > 1 {
		return props.TeamLanes
	}
	return []timelineLane{{ID: "solo", Primary: true, AliveEnd: props.Duration, Markers: props.Markers}}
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
	} else if count := len(activeTimelineMarkers(state.teamMode, props)); count > 0 {
		sunbeam.Badge(c, fmt.Sprintf("%d events", count))
	}
	reviewTimelineScopeToggle(c, state, len(props.TeamLanes) > 1)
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

func reviewTimelineScopeToggle(c *ui.Context, state *reviewTimelineState, teamAvailable bool) {
	p := sunbeam.Colors(c)
	track := ui.Row(c).Height(timelineControlButtonSize).Padding(2).Gap(2).
		Radius(timelineControlButtonSize / 2).Background(p.FlatFace).Shrink(0).
		Role(ui.RoleGroup).Label("Timeline scope")
	track.Children(func() {
		if timelineScopeSegment(c, "Solo", timelineBtnVisual{active: !state.teamMode}) && state.teamMode {
			state.teamMode = false
			state.closePopover()
		}
		if timelineScopeSegment(c, "Team", timelineBtnVisual{disabled: !teamAvailable, active: state.teamMode}) && teamAvailable && !state.teamMode {
			state.teamMode = true
			state.closePopover()
		}
	})
}

func timelineScopeSegment(c *ui.Context, label string, visual timelineBtnVisual) bool {
	const segH = timelineControlButtonSize - 4
	p := sunbeam.Colors(c)
	btn := ui.ButtonBase(c).Height(segH).Radius(segH / 2).PaddingX(sunbeam.SpaceTileInset).
		Center().Cursor(ui.CursorPointer).Label(label).Disabled(visual.disabled)
	switch {
	case visual.disabled:
		btn.Opacity(0.4).TextColor(p.MutedForeground)
	case visual.active:
		btn.Background(p.FlatThumb).TextColor(p.Foreground)
	case btn.Hovered():
		btn.Background(p.FlatFaceHover).TextColor(p.Foreground)
	default:
		btn.TextColor(p.MutedForeground)
	}
	if visual.disabled {
		sunbeam.Tooltip(btn, "Team timeline requires squad telemetry")
	}
	btn.Children(func() {
		ui.Text(c, label).SingleLine().FontSize(sunbeam.TypeCaption.Size).
			FontWeight(sunbeam.TypeLabelMD.Weight).PassThrough()
	})
	return btn.Clicked() && !visual.disabled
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

func computeTimelineLayout(totalWidth float32, laneCount int) timelineLayout {
	lanes := max(1, laneCount)
	laneH := timelineSoloLaneHeight
	if lanes > 1 {
		laneH = timelineTeamLaneHeight
	}
	return timelineLayout{
		trackLeft:  timelineTrackPadX,
		trackWidth: max(1, totalWidth-2*timelineTrackPadX),
		rulerH:     timelineRulerHeight,
		laneY:      timelineRulerHeight,
		laneH:      laneH,
		laneCount:  lanes,
		totalH:     timelineRulerHeight + float32(lanes)*laneH,
	}
}

func reviewTimelineCanvas(c *ui.Context, state *reviewTimelineState, props reviewTimelineProps) {
	p := sunbeam.Colors(c)
	lanes := activeTimelineLanes(state.teamMode, props)
	layout := computeTimelineLayout(state.canvasWidth, len(lanes))
	canvas := ui.Box(c).FillWidth().Height(layout.totalH).Radius(sunbeam.RadiusLG).
		Background(p.ArtStrip).Border(sunbeam.SpaceHairline, p.Border).Cursor(ui.CursorPointer)
	if w := canvas.Bounds().W; w > 0 && w != state.canvasWidth {
		state.canvasWidth = w
		layout = computeTimelineLayout(w, len(lanes))
	}
	laneClusters := make([][]timelineCluster, len(lanes))
	for i, lane := range lanes {
		laneClusters[i] = buildTimelineClusters(lane.Markers, props.Duration, layout.trackWidth)
	}
	hit := handleTimelineCanvasInput(c, state, timelineInputArgs{canvas, layout, laneClusters, props})
	position := state.displayPosition(props.Position, props.Duration, c.Now())
	if !state.scrubHoldUntil.IsZero() {
		if remaining := state.scrubHoldUntil.Sub(c.Now()); remaining > 0 {
			c.After(min(remaining, timelineScrubSeekGap))
		}
	}
	canvas.Draw(func(pt *ui.Painter, r ui.Rect) {
		drawTimelineCanvas(pt, r, timelineDrawArgs{p, layout, props, lanes, laneClusters, position, hit, state})
	})
	renderTimelinePopover(c, state, timelinePopoverArgs{canvas, layout, laneClusters, props})
}

func handleTimelineCanvasInput(c *ui.Context, state *reviewTimelineState, in timelineInputArgs) timelineHoverHit {
	px, py, over := in.canvas.PointerPosition()
	hit := timelineHoverHit{lane: -1, cluster: -1}
	if over && py >= in.layout.laneY && px >= in.layout.trackLeft-timelineClusterHitRadius {
		laneIdx := int((py - in.layout.laneY) / in.layout.laneH)
		if laneIdx >= 0 && laneIdx < len(in.laneClusters) {
			if ci := findNearestCluster(in.laneClusters[laneIdx], px-in.layout.trackLeft, timelineClusterHitRadius); ci >= 0 {
				hit = timelineHoverHit{lane: laneIdx, cluster: ci}
			}
		}
	}
	canSeek := in.props.Ready && !in.props.Busy && in.props.Seek != nil
	now := c.Now()
	if in.canvas.Pressed() {
		if !state.scrubbing && in.canvas.Clicked() && hit.cluster >= 0 && len(in.laneClusters[hit.lane][hit.cluster].Markers) > 1 {
			cluster := in.laneClusters[hit.lane][hit.cluster]
			state.pinCluster(hit.lane, cluster, in.layout.trackLeft+cluster.X)
		} else if canSeek {
			state.closePopover()
			target := timelineTimeForX(px-in.layout.trackLeft, in.layout.trackWidth, in.props.Duration)
			state.updateScrub(now, target, in.props)
		}
	} else {
		state.finishScrub(now, in.props)
	}
	if !state.scrubbing && hit.cluster >= 0 {
		cluster := in.laneClusters[hit.lane][hit.cluster]
		state.hoverCluster(hit.lane, cluster, in.layout.trackLeft+cluster.X)
	} else if !state.scrubbing && !state.pinned {
		state.noteHoverOut(c)
	}
	return hit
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
