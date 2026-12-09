//go:build windows

package desktop

import (
	"fmt"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/egoist/mygo/ui"
)

const reviewTimelineInset = 2.5 * sunbeam.SpaceUnit
const reviewTimelineMarkerSize = 2 * reviewTimelineInset

type reviewTimelineProps struct {
	Duration, Position time.Duration
	Events             []matchreview.Event
	Seek               func(time.Duration)
	Jump               func(string)
	Ready, Busy        bool
}

func reviewTimelineBar(c *ui.Context, props reviewTimelineProps) ui.Element {
	if props.Duration <= 0 {
		return ui.Element{}
	}
	position := max(time.Duration(0), min(props.Position, props.Duration))
	return ui.Row(c).FillWidth().AlignItems(ui.End).Gap(sunbeam.SpaceTileInset).
		Role(ui.RoleGroup).Label(locales.GameTimeline()).Children(func() {
		ui.Column(c).Grow(1).MinWidth(0).Children(func() {
			reviewTimelineMarkers(c, props)
			value := float64(position)
			sunbeam.Slider(c, &value, 0, float64(props.Duration)).FillWidth().
				Label(locales.PlaybackPosition()).
				Disabled(!props.Ready || props.Busy || props.Seek == nil)
			if value != float64(position) && props.Seek != nil && props.Ready && !props.Busy {
				props.Seek(time.Duration(value))
			}
		})
		reviewTimelineReadout(c, position, props.Duration)
	})
}

func reviewTimelineMarkers(c *ui.Context, props reviewTimelineProps) {
	active := reviewTimelineActiveEvent(props)
	ui.Box(c).FillWidth().Height(reviewTimelineMarkerSize).
		Role(ui.RoleGroup).Label(locales.JumpToEvent()).Children(func() {
		ui.Box(c).Absolute().Top(0).Bottom(0).Left(reviewTimelineInset).Right(reviewTimelineInset).
			Children(func() {
				for index, event := range props.Events {
					if event.Seekable && event.VideoTime >= 0 && event.VideoTime <= props.Duration {
						reviewTimelineMarker(c, props, reviewTimelineMarkerData{event, index == active})
					}
				}
			})
	})
}

func reviewTimelineActiveEvent(props reviewTimelineProps) int {
	active := -1
	for index, event := range props.Events {
		if !event.Seekable || event.VideoTime < 0 || event.VideoTime > props.Duration || event.VideoTime > props.Position {
			continue
		}
		if active < 0 || event.VideoTime >= props.Events[active].VideoTime {
			active = index
		}
	}
	return active
}

type reviewTimelineMarkerData struct {
	event  matchreview.Event
	active bool
}

func reviewTimelineMarker(c *ui.Context, props reviewTimelineProps, data reviewTimelineMarkerData) {
	event := data.event
	palette := sunbeam.Colors(c)
	label := locales.TimelineEvent(formatReviewTime(event.VideoTime), event.Label)
	position := 100 * float32(float64(event.VideoTime)/float64(props.Duration))
	marker := ui.ButtonBase(c).Key(event.ID).Absolute().Top(0).LeftPercent(position).
		Size(reviewTimelineMarkerSize, reviewTimelineMarkerSize).Translate(-reviewTimelineMarkerSize/2, 0).
		Cursor(ui.CursorPointer).Label(label).Disabled(!props.Ready || props.Busy || props.Jump == nil)
	sunbeam.Tooltip(marker, label).Draw(func(p *ui.Painter, bounds ui.Rect) {
		ink := palette.MutedForeground
		if data.active || marker.Hovered() {
			ink = palette.Foreground
		}
		width := 2 * sunbeam.SpaceHairline
		if data.active {
			width = sunbeam.SpaceUnit
		}
		height := 2 * sunbeam.SpaceUnit
		mark := ui.Rect{X: bounds.X + (bounds.W-width)/2, Y: bounds.Y + bounds.H - height, W: width, H: height}
		p.Fill(mark, ink, width/2)
	})
	if marker.Clicked() && props.Ready && !props.Busy && props.Jump != nil {
		props.Jump(event.ID)
	}
}

func reviewTimelineReadout(c *ui.Context, position, duration time.Duration) {
	palette := sunbeam.Colors(c)
	style := sunbeam.TypeCaption
	ui.RichText(c,
		ui.Span{Text: reviewTimelineClock(position), Weight: sunbeam.TypeLabelMD.Weight},
		ui.Span{Text: " / " + reviewTimelineClock(duration), Color: palette.MutedForeground},
	).SingleLine().FontFeatures("tnum").FontSize(style.Size).
		LineHeight(style.LineHeight).TextColor(palette.Foreground).MarginBottom(sunbeam.SpaceHairline)
}

func reviewTimelineClock(value time.Duration) string {
	seconds := int64(value / time.Second)
	if seconds >= 3600 {
		return fmt.Sprintf("%02d:%02d:%02d", seconds/3600, seconds/60%60, seconds%60)
	}
	return fmt.Sprintf("%02d:%02d", seconds/60, seconds%60)
}
