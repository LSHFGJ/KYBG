//go:build windows

package desktop

import (
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

const (
	timelinePopoverInset, timelinePopoverMinWidth, timelinePopoverMaxWidth float32 = sunbeam.SpaceCardInsetSM - sunbeam.SpaceTileInset, 56 * sunbeam.SpaceUnit, 80 * sunbeam.SpaceUnit
	timelinePopoverMaxItems                                                        = 6
	timelineHoverCloseDelay, timelineScrubSeekGap                                  = 180 * time.Millisecond, 45 * time.Millisecond
	timelineScrubHoldWindow, timelineScrubCatchupTol                               = 350 * time.Millisecond, 150 * time.Millisecond
)

type reviewTimelineState struct {
	teamMode, scrubbing, scrubResume, popoverOpen, pinned bool
	canvasWidth, anchorX                                  float32
	scrubTarget, scrubLastSent                            time.Duration
	scrubLastAt, scrubHoldUntil, hoverOutAt               time.Time
	activeKey                                             string
	popoverBounds                                         ui.Rect
}

func (s *reviewTimelineState) reset() {
	s.scrubbing, s.scrubResume, s.scrubTarget = false, false, 0
	s.scrubLastSent, s.scrubLastAt, s.scrubHoldUntil = -1, time.Time{}, time.Time{}
	s.closePopover()
}

func (s *reviewTimelineState) displayPosition(actual, duration time.Duration, now time.Time) time.Duration {
	clamped := clampMatchTime(actual, duration)
	if s.scrubbing {
		return clampMatchTime(s.scrubTarget, duration)
	}
	if s.scrubHoldUntil.IsZero() {
		return clamped
	}
	if abs := max(clamped-s.scrubTarget, s.scrubTarget-clamped); abs <= timelineScrubCatchupTol || !now.Before(s.scrubHoldUntil) {
		s.scrubHoldUntil = time.Time{}
		return clamped
	}
	return clampMatchTime(s.scrubTarget, duration)
}

func (s *reviewTimelineState) updateScrub(now time.Time, target time.Duration, props reviewTimelineProps) {
	if !s.scrubbing {
		s.scrubbing, s.scrubLastSent, s.scrubLastAt, s.scrubHoldUntil = true, -1, time.Time{}, time.Time{}
		if props.Playing && props.TogglePlay != nil {
			s.scrubResume = true
			props.TogglePlay(now)
		}
	}
	s.scrubTarget = clampMatchTime(target, props.Duration)
	if props.Seek == nil || s.scrubTarget == s.scrubLastSent {
		return
	}
	if s.scrubLastAt.IsZero() || now.Sub(s.scrubLastAt) >= timelineScrubSeekGap {
		s.scrubLastSent, s.scrubLastAt = s.scrubTarget, now
		props.Seek(s.scrubTarget)
	}
}

func (s *reviewTimelineState) finishScrub(now time.Time, props reviewTimelineProps) {
	if !s.scrubbing {
		return
	}
	s.scrubbing = false
	if props.Seek != nil && s.scrubTarget != s.scrubLastSent {
		s.scrubLastSent = s.scrubTarget
		props.Seek(s.scrubTarget)
	}
	s.scrubHoldUntil = now.Add(timelineScrubHoldWindow)
	if s.scrubResume {
		s.scrubResume = false
		if !props.Playing && props.TogglePlay != nil {
			props.TogglePlay(now)
		}
	}
}

func (s *reviewTimelineState) closePopover() {
	s.popoverOpen, s.pinned, s.activeKey = false, false, ""
	s.hoverOutAt, s.popoverBounds = time.Time{}, ui.Rect{}
}

func (s *reviewTimelineState) hoverCluster(laneIdx int, cluster timelineCluster, anchorX float32) {
	if s.pinned {
		return
	}
	s.popoverOpen, s.activeKey, s.anchorX, s.hoverOutAt = true, laneClusterKey(laneIdx, cluster), anchorX, time.Time{}
}

func (s *reviewTimelineState) pinCluster(laneIdx int, cluster timelineCluster, anchorX float32) {
	key := laneClusterKey(laneIdx, cluster)
	if s.pinned && s.activeKey == key {
		s.closePopover()
		return
	}
	s.popoverOpen, s.pinned, s.activeKey, s.anchorX, s.hoverOutAt = true, true, key, anchorX, time.Time{}
}

func (s *reviewTimelineState) scrubAt(now time.Time, x float32, tl *timelineController) {
	s.updateScrub(now, timelineTimeForX(x-tl.curLayout.trackLeft, tl.curLayout.trackWidth, tl.curProps.Duration), tl.curProps)
	tl.refreshPlayback()
}

func stopTimer(fn *func()) {
	if *fn != nil {
		(*fn)()
		*fn = nil
	}
}
func (tl *timelineController) cancelTimers() { tl.cancelHoverClose(); stopTimer(&tl.holdCancel) }
func (tl *timelineController) cancelHoverClose() {
	stopTimer(&tl.hoverCancel)
	tl.state.hoverOutAt = time.Time{}
}
func (tl *timelineController) dismissPopover() {
	tl.cancelHoverClose()
	tl.state.closePopover()
	tl.syncPopoverSignals()
	tl.app.notifyOverlay()
}
func (tl *timelineController) scheduleHoverClose() {
	if !tl.state.popoverOpen || tl.state.pinned || tl.canvasHover || tl.panelHover {
		return
	}
	tl.cancelHoverClose()
	tl.state.hoverOutAt = tl.c.Now()
	tl.hoverCancel = tl.c.After(timelineHoverCloseDelay, func() {
		tl.hoverCancel = nil
		if !tl.state.pinned && !tl.canvasHover && !tl.panelHover {
			tl.dismissPopover()
		}
	})
}
func (tl *timelineController) syncPopoverSignals() {
	tl.popoverOpen.Set(tl.state.popoverOpen)
	tl.activeKey.Set(tl.state.activeKey)
	tl.anchorX.Set(tl.state.anchorX)
	if !tl.state.popoverOpen {
		tl.state.popoverBounds = ui.Rect{}
	}
}
func (tl *timelineController) scheduleHoldRefresh() {
	stopTimer(&tl.holdCancel)
	rem := time.Until(tl.state.scrubHoldUntil)
	if tl.state.scrubHoldUntil.IsZero() || rem <= 0 {
		tl.refreshPlayback()
		return
	}
	tl.holdCancel = tl.c.After(min(rem, timelineScrubSeekGap), func() {
		tl.holdCancel = nil
		tl.refreshPlayback()
		if !tl.state.scrubHoldUntil.IsZero() {
			tl.scheduleHoldRefresh()
		}
	})
}

func (tl *timelineController) clusterAt(hit timelineHoverHit) (timelineCluster, bool) {
	if hit.lane < 0 || hit.lane >= len(tl.curClusters) || hit.cluster < 0 || hit.cluster >= len(tl.curClusters[hit.lane]) {
		return timelineCluster{}, false
	}
	return tl.curClusters[hit.lane][hit.cluster], true
}
func (tl *timelineController) canSeek() bool {
	return tl.curProps.Ready && !tl.curProps.Busy && tl.curProps.Seek != nil
}
func (tl *timelineController) handleHoverMove(x, y float32) {
	tl.updateHover(tl.hitTest(x, y))
}

func (tl *timelineController) handlePointer(ev ui.PointerEvent) {
	if ev.Kind == ui.PointerPress && ev.Button != 0 {
		return
	}
	now, hit := tl.c.Now(), tl.hitTest(ev.X, ev.Y)
	if ev.Kind == ui.PointerPress {
		tl.pressPointer(ev, hit, tl.canSeek())
		return
	}
	if ev.Kind == ui.PointerMove && tl.state.scrubbing && tl.canSeek() {
		tl.state.scrubAt(now, ev.X, tl)
		return
	}
	if (ev.Kind == ui.PointerRelease || ev.Kind == ui.PointerCancel) && tl.state.scrubbing {
		tl.state.finishScrub(now, tl.curProps)
		tl.scheduleHoldRefresh()
	}
	tl.updateHover(hit)
}
func (tl *timelineController) pressPointer(ev ui.PointerEvent, hit timelineHoverHit, canSeek bool) {
	if c, ok := tl.clusterAt(hit); ok && len(c.Markers) > 1 {
		tl.cancelHoverClose()
		tl.state.pinCluster(hit.lane, c, tl.curLayout.trackLeft+c.X)
		tl.syncPopoverSignals()
	} else if canSeek {
		tl.dismissPopover()
		tl.state.scrubAt(tl.c.Now(), ev.X, tl)
	}
}
func (tl *timelineController) setHoverHit(hit timelineHoverHit) {
	if tl.curHit != hit {
		tl.curHit = hit
		tl.hoverHitSig.Set(hit)
	}
}
func (tl *timelineController) updateHover(hit timelineHoverHit) {
	tl.setHoverHit(hit)
	if tl.state.scrubbing {
		return
	}
	if c, ok := tl.clusterAt(hit); ok {
		tl.cancelHoverClose()
		tl.state.hoverCluster(hit.lane, c, tl.curLayout.trackLeft+c.X)
		tl.syncPopoverSignals()
	} else if !tl.state.pinned {
		tl.scheduleHoverClose()
	}
}
func (tl *timelineController) hitTest(px, py float32) timelineHoverHit {
	laneIdx := int((py - tl.curLayout.laneY) / tl.curLayout.laneH)
	if py < tl.curLayout.laneY || px < tl.curLayout.trackLeft-timelineClusterHitRadius || laneIdx < 0 || laneIdx >= len(tl.curClusters) {
		return timelineHoverHit{-1, -1}
	}
	if ci := findNearestCluster(tl.curClusters[laneIdx], px-tl.curLayout.trackLeft, timelineClusterHitRadius); ci >= 0 {
		return timelineHoverHit{laneIdx, ci}
	}
	return timelineHoverHit{-1, -1}
}

func renderTimelinePopover(anchor ui.Element, tl *timelineController) {
	state, place := tl.state, ui.Placement{Side: ui.SideTop, Align: style.Center, Offset: sunbeam.SpaceTileInset}
	ui.PopoverBase(anchor, tl.popoverOpen, func(panel ui.Element) {
		panel.Style(sunbeam.PanelSurfaceStyle(), style.Radius(sunbeam.RadiusFocus), style.Padding(timelinePopoverInset),
			style.Gap(sunbeam.SpaceUnit), style.MinWidth(timelinePopoverMinWidth), style.MaxWidth(timelinePopoverMaxWidth),
		).OnHover(func(in bool) {
			tl.panelHover = in
			if in {
				tl.cancelHoverClose()
			} else {
				tl.scheduleHoverClose()
			}
		}).Children(func() {
			sunbeam.Layer(sunbeam.Raised, func() {
				ui.Dynamic(func() {
					_ = tl.modelRev.Get()
					if c, ok := findLaneClusterByKey(tl.curClusters, tl.activeKey.Get()); ok {
						renderTimelineClusterList(tl, c)
					}
				})
			})
		})
		size := panel.Size()
		ui.Watch(func() ui.Rect {
			_ = size.Get()
			if !tl.popoverOpen.Get() {
				return ui.Rect{}
			}
			return panel.Bounds()
		}, func(next, _ ui.Rect) {
			if tl.popoverOpen.Peek() && next != state.popoverBounds {
				state.popoverBounds = syncFloatingOverlayBounds(state.popoverOpen, next, tl.app.notifyOverlay)
			}
		})
	}, place)
	ui.Watch(tl.popoverOpen.Get, func(open, _ bool) {
		if !open && state.popoverOpen {
			tl.dismissPopover()
		}
	})
}
