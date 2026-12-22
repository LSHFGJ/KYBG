//go:build windows

package desktop

import (
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

const (
	timelineControlButtonSize float32 = 7 * sunbeam.SpaceUnit   // 28 DIP compact round control
	timelineControlIconSize   float32 = 3.5 * sunbeam.SpaceUnit // 14 DIP
	timelineZoneBandHeight    float32 = 4 * sunbeam.SpaceUnit   // 16 DIP top ZONE 1..9 strip
	timelineRulerHeight       float32 = 8 * sunbeam.SpaceUnit   // 32 DIP fused zone + time ruler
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
	Duration, Position   time.Duration
	Phases               []timelineSpan
	Markers              []timelineMarker
	TeamLanes            []timelineLane
	Seek                 func(time.Duration)
	Jump                 func(string)
	TogglePlay           func(time.Time)
	Playing, Ready, Busy bool
}

type timelineIconBtn struct {
	icon     *ui.SVG
	label    string
	disabled func() bool
	onClick  func()
}
type timelineStructKey struct {
	rev, map3d, dur        uint64
	phases, markers, teams int
}

type timelineController struct {
	app                                    *app
	c                                      *ui.Context
	state                                  *reviewTimelineState
	hasTimeline, playingSig, canEditSig    *ui.Signal[bool]
	teamAvailSig, teamModeSig, popoverOpen *ui.Signal[bool]
	modelRev                               *ui.Signal[uint64]
	posSig, durationSig                    *ui.Signal[time.Duration]
	activeKey                              *ui.Signal[string]
	anchorX                                *ui.Signal[float32]
	hoverHitSig                            *ui.Signal[timelineHoverHit]
	curProps                               reviewTimelineProps
	curPalette                             *sunbeam.Palette
	curLanes                               []timelineLane
	curClusters                            [][]timelineCluster
	curLayout                              timelineLayout
	curPos                                 time.Duration
	curHit                                 timelineHoverHit
	canvas                                 ui.Element
	canvasHover, panelHover                bool
	hoverCancel, holdCancel                func()
	lastKey                                timelineStructKey
}

func newTimelineController(a *app, c *ui.Context) *timelineController {
	st := &a.review.timeline
	return &timelineController{
		app: a, c: c, state: st, curPalette: sunbeam.Colors(),
		hasTimeline: ui.NewSignal(false), modelRev: ui.NewSignal(uint64(1)),
		posSig: ui.NewSignal(time.Duration(0)), durationSig: ui.NewSignal(time.Duration(0)),
		playingSig: ui.NewSignal(false), canEditSig: ui.NewSignal(false), teamAvailSig: ui.NewSignal(false),
		teamModeSig: ui.NewSignal(st.teamMode), popoverOpen: ui.NewSignal(st.popoverOpen),
		activeKey: ui.NewSignal(st.activeKey), anchorX: ui.NewSignal(st.anchorX),
		hoverHitSig: ui.NewSignal(timelineHoverHit{-1, -1}), curHit: timelineHoverHit{-1, -1},
	}
}

func (a *app) reviewTimelineSection() {
	tl := newTimelineController(a, ui.Current())
	ui.OnCleanup(tl.cancelTimers)
	type syncTick struct{ rev, map3d, play uint64 }
	tl.syncFromApp(a.sig.review.Peek(), a.sig.map3d.Peek())
	ui.Watch(func() syncTick {
		return syncTick{a.sig.review.Get(), a.sig.map3d.Get(), a.sig.playback.Get()}
	}, func(cur, _ syncTick) {
		tl.syncFromApp(cur.rev, cur.map3d)
	})
	ui.Show(tl.hasTimeline, func() {
		ui.Column().Style(s.Width(s.Fill), s.Gap(sunbeam.SpaceUnit), s.NoShrink(true)).
			Role(ui.RoleGroup).Label(locales.GameTimeline()).Children(func() {
			reviewTimelineTransport(tl)
			reviewTimelineCanvas(tl)
		})
	})
}

func (tl *timelineController) syncFromApp(rev, map3d uint64) {
	p := tl.app.reviewTimelineProps(tl.c.Now())
	key := timelineStructKey{rev, map3d, uint64(p.Duration), len(p.Phases), len(p.Markers), len(p.TeamLanes)}
	structural := key != tl.lastKey
	tl.curProps, tl.lastKey = p, key
	if p.Duration <= 0 {
		tl.dismissPopover()
		tl.hasTimeline.Set(false)
		return
	}
	teamAvail := len(p.TeamLanes) > 1
	if tl.state.teamMode && !teamAvail {
		tl.state.teamMode = false
	}
	tl.teamAvailSig.Set(teamAvail)
	tl.teamModeSig.Set(tl.state.teamMode)
	tl.playingSig.Set(p.Playing)
	tl.canEditSig.Set(p.Ready && !p.Busy)
	if structural {
		tl.durationSig.Set(p.Duration)
		tl.rebuildGeometry()
		tl.syncPopoverSignals()
	}
	tl.refreshPlayback()
	tl.hasTimeline.Set(true)
}

func (tl *timelineController) refreshPlayback() {
	tl.curPos = tl.state.displayPosition(tl.curProps.Position, tl.curProps.Duration, tl.c.Now())
	tl.posSig.Set(tl.curPos)
}
func (tl *timelineController) rebuildGeometry() {
	tl.curLanes = activeTimelineLanes(tl.state.teamMode, tl.curProps)
	tl.curLayout = computeTimelineLayout(tl.state.canvasWidth, len(tl.curLanes))
	clusters := make([][]timelineCluster, len(tl.curLanes))
	for i, lane := range tl.curLanes {
		clusters[i] = buildTimelineClusters(lane.Markers, tl.curProps.Duration, tl.curLayout.trackWidth)
	}
	tl.curClusters = clusters
	if tl.state.popoverOpen {
		if _, ok := findLaneClusterByKey(tl.curClusters, tl.state.activeKey); !ok {
			tl.state.closePopover()
		}
	}
	tl.modelRev.Set(tl.modelRev.Peek() + 1)
}
func (tl *timelineController) setTeamMode(enabled bool) {
	if tl.state.teamMode == enabled || (enabled && !tl.teamAvailSig.Peek()) {
		return
	}
	tl.state.teamMode = enabled
	tl.dismissPopover()
	tl.teamModeSig.Set(enabled)
	tl.rebuildGeometry()
	tl.app.notifyReview()
}

func reviewTimelineTransport(tl *timelineController) {
	nav := func() []timelineMarker {
		_ = tl.modelRev.Get()
		return activeTimelineMarkers(tl.teamModeSig.Get(), tl.curProps)
	}
	disabledFor := func(find func([]timelineMarker, time.Duration) (timelineMarker, bool)) func() bool {
		return func() bool { _, ok := find(nav(), tl.posSig.Get()); return !tl.canEditSig.Get() || !ok }
	}
	jumpStep := func(find func([]timelineMarker, time.Duration) (timelineMarker, bool)) func() {
		return func() {
			if m, ok := find(activeTimelineMarkers(tl.state.teamMode, tl.curProps), tl.curPos); ok {
				jumpToTimelineMarker(tl.curProps, m)
			}
		}
	}
	ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Gap(sunbeam.SpaceUnit)).Children(func() {
		reviewTimelinePlayButton(tl)
		reviewTimelineIconButton(timelineIconBtn{timelinePrevIcon, "Previous event", disabledFor(prevTimelineMarker), jumpStep(prevTimelineMarker)})
		reviewTimelineIconButton(timelineIconBtn{timelineNextIcon, "Next event", disabledFor(nextTimelineMarker), jumpStep(nextTimelineMarker)})
		reviewTimelineReadout(tl.posSig, tl.durationSig)
		reviewTimelineZoneBadge(tl.posSig, func() []timelineSpan { _ = tl.modelRev.Get(); return tl.curProps.Phases })
		ui.Spacer().Style(s.Grow(1))
		reviewTimelineScopeToggle(tl)
	})
}

func timelineIcon(svg *ui.SVG) {
	ui.Icon(svg).Style(s.Width(timelineControlIconSize), s.Height(timelineControlIconSize)).PassThrough(true).AccessHidden(true)
}
func timelineRoundBtnStyle() s.Attr {
	return s.Of(
		s.Width(timelineControlButtonSize), s.Height(timelineControlButtonSize),
		s.Radius(timelineControlButtonSize/2), s.NoShrink(true), s.Align(s.Center), s.Justify(s.Center), s.Cursor(s.CursorPointer),
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			return s.Of(s.TextColor(p.MutedForeground), s.Hover(s.Background(p.FlatFaceHover), s.TextColor(p.Foreground)),
				s.Pressed(s.Background(p.FlatFacePressed), s.TextColor(p.Foreground)), s.Disabled(s.Opacity(0.4), s.TextColor(p.MutedForeground)))
		}),
	)
}

func reviewTimelinePlayButton(tl *timelineController) {
	disabled := func() bool { return !tl.canEditSig.Get() || tl.curProps.TogglePlay == nil }
	label := func() string {
		if tl.playingSig.Get() {
			return locales.Pause()
		}
		return locales.Play()
	}
	ui.ButtonBase().Style(timelineRoundBtnStyle()).Label(label).Disabled(disabled).OnClick(func() {
		if !disabled() && tl.curProps.TogglePlay != nil {
			tl.curProps.TogglePlay(tl.c.Now())
		}
	}).Children(func() {
		ui.Show(tl.playingSig, func() { timelineIcon(timelinePauseIcon) }, func() { timelineIcon(timelinePlayIcon) })
	})
}
func reviewTimelineIconButton(b timelineIconBtn) {
	btn := ui.ButtonBase().Style(timelineRoundBtnStyle()).Label(b.label).Disabled(b.disabled).OnClick(func() {
		if !b.disabled() {
			b.onClick()
		}
	})
	sunbeam.Tooltip(btn, b.label).Children(func() { timelineIcon(b.icon) })
}
func reviewTimelineScopeToggle(tl *timelineController) {
	ui.Row().Style(s.Height(timelineControlButtonSize), s.Padding(2), s.Gap(2), s.Radius(timelineControlButtonSize/2), s.NoShrink(true),
		s.Background(func() s.Color { return sunbeam.Colors().FlatFace })).Role(ui.RoleGroup).Label("Timeline scope").Children(func() {
		timelineScopeSegment(tl, "Solo", false)
		timelineScopeSegment(tl, "Team", true)
	})
}
func timelineScopeSegment(tl *timelineController, label string, team bool) {
	const segH = timelineControlButtonSize - 4
	disabled := func() bool { return team && !tl.teamAvailSig.Get() }
	btn := ui.ButtonBase().Label(label).Disabled(disabled).Style(
		s.Height(segH), s.Radius(segH/2), s.PaddingX(sunbeam.SpaceTileInset), s.Align(s.Center), s.Justify(s.Center), s.Cursor(s.CursorPointer),
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			if tl.teamModeSig.Get() == team && !disabled() {
				return s.Of(s.Background(p.FlatThumb), s.TextColor(p.Foreground))
			}
			return s.Of(s.TextColor(p.MutedForeground), s.Hover(s.Background(p.FlatFaceHover), s.TextColor(p.Foreground)), s.Disabled(s.Opacity(0.4), s.TextColor(p.MutedForeground)))
		}),
	).OnClick(func() { tl.setTeamMode(team) })
	if team {
		sunbeam.Tooltip(btn, "Team timeline requires squad telemetry")
	}
	btn.Children(func() {
		ui.Text(label).Style(s.SingleLine(true), s.FontSize(sunbeam.TypeCaption.Size), s.FontWeight(sunbeam.TypeLabelMD.Weight)).PassThrough(true)
	})
}

func reviewTimelineCanvas(tl *timelineController) {
	canvas := ui.Box().Style(
		s.Width(s.Fill), s.Radius(sunbeam.RadiusLG), s.BorderWidth(sunbeam.SpaceHairline), s.Cursor(s.CursorPointer),
		s.Height(func() s.Length {
			_, _ = tl.teamModeSig.Get(), tl.modelRev.Get()
			return s.Px(computeTimelineLayout(tl.state.canvasWidth, len(tl.curLanes)).totalH)
		}),
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			return s.Of(s.Background(p.ArtStrip), s.BorderColor(p.Border))
		}),
	)
	tl.canvas = canvas
	size := canvas.Size()
	ui.Effect(func() {
		if w := size.Get().Width; w > 0 && w != tl.state.canvasWidth {
			tl.state.canvasWidth = w
			tl.rebuildGeometry()
		}
	})
	ui.Effect(func() {
		tl.curPalette = sunbeam.Colors()
		_, _, _ = tl.posSig.Get(), tl.modelRev.Get(), tl.teamModeSig.Get()
		_, _, _ = tl.hoverHitSig.Get(), tl.popoverOpen.Get(), tl.activeKey.Get()
		canvas.Repaint()
	})
	canvas.OnHover(func(in bool) {
		tl.canvasHover = in
		if in {
			tl.cancelHoverClose()
		} else {
			tl.setHoverHit(timelineHoverHit{-1, -1})
			tl.scheduleHoverClose()
		}
	}).OnPointer(tl.handlePointer).Draw(func(pt *ui.Painter, r ui.Rect) {
		drawTimelineCanvas(pt, r, timelineDrawArgs{tl.curPalette, tl.curLayout, tl.curProps, tl.curLanes, tl.curClusters, tl.curPos, tl.curHit, tl.state})
	})
	renderTimelinePopover(canvas, tl)
}
