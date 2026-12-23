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
	Independent          bool
}

type timelineIconBtn struct {
	icon     *ui.SVG
	label    string
	disabled func() bool
	onClick  func()
}
type timelineStructKey struct {
	rev, dur               uint64
	recordingID            string
	independent            bool
	phases, markers, teams int
}

func (a *app) makeTimelineStructKey(rev uint64, p reviewTimelineProps) timelineStructKey {
	return timelineStructKey{
		rev: rev, dur: uint64(p.Duration),
		recordingID: a.review.selected.ID, independent: p.Independent,
		phases: len(p.Phases), markers: len(p.Markers), teams: len(p.TeamLanes),
	}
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
	st, now := &a.review.timeline, c.Now()
	p := a.reviewTimelineProps(now)
	has, teamAvail := p.Duration > 0, p.Duration > 0 && len(p.TeamLanes) > 1
	if !teamAvail {
		st.teamMode = false
	}
	if !has {
		st.closePopover()
	}
	lanes := activeTimelineLanes(st.teamMode, p)
	layout := computeTimelineLayout(st.canvasWidth, len(lanes))
	clusters := buildLaneClusters(lanes, p.Duration, layout.trackWidth)
	pos, rev := st.displayPosition(p.Position, p.Duration, now), a.sig.review.Peek()
	return &timelineController{
		app: a, c: c, state: st, curPalette: ui.Untrack(sunbeam.Colors),
		curProps: p, curLanes: lanes, curLayout: layout, curClusters: clusters, curPos: pos,
		lastKey:     a.makeTimelineStructKey(rev, p),
		hasTimeline: ui.NewSignal(has), modelRev: ui.NewSignal(uint64(1)),
		posSig: ui.NewSignal(pos), durationSig: ui.NewSignal(p.Duration),
		playingSig: ui.NewSignal(has && p.Playing), canEditSig: ui.NewSignal(has && p.Ready && !p.Busy),
		teamAvailSig: ui.NewSignal(teamAvail), teamModeSig: ui.NewSignal(st.teamMode),
		popoverOpen: ui.NewSignal(st.popoverOpen), activeKey: ui.NewSignal(st.activeKey),
		anchorX: ui.NewSignal(st.anchorX), hoverHitSig: ui.NewSignal(timelineHoverHit{-1, -1}),
		curHit: timelineHoverHit{-1, -1},
	}
}

func buildLaneClusters(lanes []timelineLane, duration time.Duration, trackWidth float32) [][]timelineCluster {
	clusters := make([][]timelineCluster, len(lanes))
	for i, lane := range lanes {
		clusters[i] = buildTimelineClusters(lane.Markers, duration, trackWidth)
	}
	return clusters
}

func (a *app) reviewTimelineSection() {
	tl := newTimelineController(a, ui.Current())
	ui.OnCleanup(tl.cancelTimers)
	type syncTick struct{ rev, map3d, play uint64 }
	ui.Watch(func() syncTick {
		return syncTick{a.sig.review.Get(), a.sig.map3d.Get(), a.sig.playback.Get()}
	}, func(cur, _ syncTick) {
		tl.syncFromApp(cur.rev)
	})
	ui.Show(tl.hasTimeline, func() {
		ui.Column().Style(s.Width(s.Fill), s.Gap(sunbeam.SpaceUnit), s.NoShrink(true)).
			Role(ui.RoleGroup).Label(locales.GameTimeline()).Children(func() {
			reviewTimelineTransport(tl)
			reviewTimelineCanvas(tl)
		})
	})
}

func (tl *timelineController) syncFromApp(rev uint64) {
	p := tl.app.reviewTimelineProps(tl.c.Now())
	key := tl.app.makeTimelineStructKey(rev, p)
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
	tl.curClusters = buildLaneClusters(tl.curLanes, tl.curProps.Duration, tl.curLayout.trackWidth)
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
	ui.Watch(func() float32 { return size.Get().Width }, func(w, _ float32) {
		if w > 0 && w != tl.state.canvasWidth {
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
	var anchor ui.Element
	canvas.Children(func() {
		anchor = ui.Box().Style(
			s.Position(s.Absolute),
			s.Left(func() s.Length { return s.Px(max(0, tl.anchorX.Get()-timelineClusterHitRadius)) }),
			s.Top(0),
			s.Width(2*timelineClusterHitRadius),
			s.Height(s.Fill),
		).PassThrough(true).AccessHidden(true)
	})
	canvas.OnHover(func(in bool) {
		tl.canvasHover = in
		if in {
			tl.cancelHoverClose()
		} else {
			tl.setHoverHit(timelineHoverHit{-1, -1})
			tl.scheduleHoverClose()
		}
	}).OnPointerMove(tl.handleHoverMove).OnPointer(tl.handlePointer).Draw(func(pt *ui.Painter, r ui.Rect) {
		drawTimelineCanvas(pt, r, timelineDrawArgs{tl.curPalette, tl.curLayout, tl.curProps, tl.curLanes, tl.curClusters, tl.curPos, tl.curHit, tl.state})
	})
	renderTimelinePopover(anchor, tl)
}
