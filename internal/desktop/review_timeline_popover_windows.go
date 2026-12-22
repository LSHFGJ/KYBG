//go:build windows

package desktop

import (
	"fmt"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/ui"
)

const (
	timelinePopoverInset    float32 = sunbeam.SpaceCardInsetSM - sunbeam.SpaceTileInset // 16 DIP
	timelinePopoverMinWidth float32 = 56 * sunbeam.SpaceUnit                            // 224 DIP
	timelinePopoverMaxWidth float32 = 80 * sunbeam.SpaceUnit                            // 320 DIP
	timelinePopoverMaxItems         = 6
	timelineHoverCloseDelay         = 180 * time.Millisecond
	timelineScrubSeekGap            = 45 * time.Millisecond
	timelineScrubHoldWindow         = 350 * time.Millisecond
	timelineScrubCatchupTol         = 150 * time.Millisecond
)

type reviewTimelineState struct {
	teamMode       bool
	canvasWidth    float32
	scrubbing      bool
	scrubResume    bool
	scrubTarget    time.Duration
	scrubLastSent  time.Duration
	scrubLastAt    time.Time
	scrubHoldUntil time.Time
	popoverOpen    bool
	pinned         bool
	activeKey      string
	anchorX        float32
	hoverOutAt     time.Time
	popoverBounds  ui.Rect
}

type timelinePopoverArgs struct {
	canvas       ui.Element
	layout       timelineLayout
	laneClusters [][]timelineCluster
	props        reviewTimelineProps
}

type timelinePopoverRowArgs struct {
	marker timelineMarker
	props  reviewTimelineProps
}

func (s *reviewTimelineState) reset() {
	s.scrubbing = false
	s.scrubResume = false
	s.scrubTarget = 0
	s.scrubLastSent = -1
	s.scrubLastAt = time.Time{}
	s.scrubHoldUntil = time.Time{}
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
	delta := clamped - s.scrubTarget
	if delta < 0 {
		delta = -delta
	}
	if delta <= timelineScrubCatchupTol || !now.Before(s.scrubHoldUntil) {
		s.scrubHoldUntil = time.Time{}
		return clamped
	}
	return clampMatchTime(s.scrubTarget, duration)
}

func (s *reviewTimelineState) updateScrub(now time.Time, target time.Duration, props reviewTimelineProps) {
	if !s.scrubbing {
		s.scrubbing = true
		s.scrubLastSent = -1
		s.scrubLastAt = time.Time{}
		s.scrubHoldUntil = time.Time{}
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
		s.scrubLastSent = s.scrubTarget
		s.scrubLastAt = now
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
	s.popoverOpen = false
	s.pinned = false
	s.activeKey = ""
	s.hoverOutAt = time.Time{}
	s.popoverBounds = ui.Rect{}
}

func (s *reviewTimelineState) hoverCluster(laneIdx int, cluster timelineCluster, anchorX float32) {
	if s.pinned {
		return
	}
	s.popoverOpen = true
	s.activeKey = laneClusterKey(laneIdx, cluster)
	s.anchorX = anchorX
	s.hoverOutAt = time.Time{}
}

func (s *reviewTimelineState) pinCluster(laneIdx int, cluster timelineCluster, anchorX float32) {
	key := laneClusterKey(laneIdx, cluster)
	if s.pinned && s.activeKey == key {
		s.closePopover()
		return
	}
	s.popoverOpen = true
	s.pinned = true
	s.activeKey = key
	s.anchorX = anchorX
	s.hoverOutAt = time.Time{}
}

func (s *reviewTimelineState) noteHoverOut(c *ui.Context) {
	if !s.popoverOpen || s.pinned {
		return
	}
	now := c.Now()
	if s.hoverOutAt.IsZero() {
		s.hoverOutAt = now
	}
	remaining := timelineHoverCloseDelay - now.Sub(s.hoverOutAt)
	if remaining <= 0 {
		s.closePopover()
		c.Invalidate()
		return
	}
	c.After(remaining)
}

type timelineClusterListArgs struct {
	cluster timelineCluster
	props   reviewTimelineProps
}

func renderTimelinePopover(c *ui.Context, state *reviewTimelineState, args timelinePopoverArgs) {
	cluster, ok := findLaneClusterByKey(args.laneClusters, state.activeKey)
	if !state.popoverOpen || !ok {
		state.popoverBounds = ui.Rect{}
		if !ok && state.popoverOpen {
			state.closePopover()
		}
		return
	}
	panel := ui.PopoverBase(c, args.canvas, &state.popoverOpen, func(panel ui.Element) {
		panel.AttachTo(args.canvas, ui.AnchorTopStart, ui.AnchorBottomStart).
			Margin(0, 0, sunbeam.SpaceTileInset, max(0, state.anchorX-timelinePopoverMinWidth/2)).
			Padding(timelinePopoverInset).Gap(sunbeam.SpaceUnit).
			MinWidth(timelinePopoverMinWidth).MaxWidth(timelinePopoverMaxWidth)
		sunbeam.PanelSurface(c, panel)
		panel.Radius(sunbeam.RadiusFocus).Children(func() {
			sunbeam.Layer(sunbeam.Raised, func() {
				renderTimelineClusterList(c, state, timelineClusterListArgs{cluster, args.props})
			})
		})
	})
	if panel.Dismissed() {
		state.closePopover()
		return
	}
	state.popoverBounds = syncFloatingOverlayBounds(c, state.popoverOpen, panel.Bounds())
	if panel.Hovered() || panel.FocusWithin() {
		state.hoverOutAt = time.Time{}
	}
}

func renderTimelineClusterList(c *ui.Context, state *reviewTimelineState, args timelineClusterListArgs) {
	p := sunbeam.Colors(c)
	shown := min(len(args.cluster.Markers), timelinePopoverMaxItems)
	for i := range shown {
		renderTimelinePopoverRow(c, state, timelinePopoverRowArgs{args.cluster.Markers[i], args.props})
	}
	if extra := len(args.cluster.Markers) - shown; extra > 0 {
		ui.Text(c, fmt.Sprintf("+%d more events", extra)).
			FontSize(sunbeam.TypeCaption.Size).TextColor(p.MutedForeground).PaddingLeft(sunbeam.SpaceTileInset)
	}
}

func renderTimelinePopoverRow(c *ui.Context, state *reviewTimelineState, args timelinePopoverRowArgs) {
	p := sunbeam.Colors(c)
	marker := args.marker
	text := marker.Label
	if marker.Detail != "" {
		text = marker.Detail + " · " + marker.Label
	}
	row := ui.ButtonBase(c).Key(marker.ID).FillWidth().Padding(sunbeam.SpaceUnit, sunbeam.SpaceTileInset).
		Radius(sunbeam.RadiusLG).Row().AlignItems(ui.Center).Gap(sunbeam.SpaceTileInset).
		Cursor(ui.CursorPointer).Label(text)
	if row.Hovered() {
		row.Background(p.FlatFaceHover)
	}
	row.Children(func() {
		ui.Box(c).Size(8, 8).Radius(4).Shrink(0).Background(timelineMarkerColor(p, marker.Kind))
		ui.Text(c, reviewTimelineClock(marker.Time)).SingleLine().Shrink(0).
			FontFeatures("tnum").FontSize(sunbeam.TypeCaption.Size).TextColor(p.MutedForeground)
		ui.Text(c, text).SingleLine().Grow(1).MinWidth(0).
			FontSize(sunbeam.TypeBodySM.Size).TextColor(p.Foreground)
	})
	if row.Clicked() {
		jumpToTimelineMarker(args.props, marker)
		state.closePopover()
	}
}

func jumpToTimelineMarker(props reviewTimelineProps, marker timelineMarker) {
	if !props.Ready || props.Busy {
		return
	}
	if marker.JumpEventID != "" && props.Jump != nil {
		props.Jump(marker.JumpEventID)
		return
	}
	if props.Seek != nil {
		props.Seek(marker.Time)
	}
}

func laneClusterKey(laneIdx int, cluster timelineCluster) string {
	if len(cluster.Markers) == 0 {
		return ""
	}
	return fmt.Sprintf("%d:%s:%d", laneIdx, cluster.Markers[0].ID, len(cluster.Markers))
}

func findLaneClusterByKey(laneClusters [][]timelineCluster, key string) (timelineCluster, bool) {
	if key == "" {
		return timelineCluster{}, false
	}
	for laneIdx, clusters := range laneClusters {
		for _, cluster := range clusters {
			if laneClusterKey(laneIdx, cluster) == key {
				return cluster, true
			}
		}
	}
	return timelineCluster{}, false
}
