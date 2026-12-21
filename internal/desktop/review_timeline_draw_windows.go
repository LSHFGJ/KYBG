//go:build windows

package desktop

import (
	"fmt"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/ui"
)

type timelineDrawArgs struct {
	palette    *sunbeam.Palette
	layout     timelineLayout
	props      reviewTimelineProps
	position   time.Duration
	clusters   []timelineCluster
	hoveredIdx int
	state      *reviewTimelineState
}

type timelineClusterDraw struct {
	cx      float32
	cy      float32
	palette *sunbeam.Palette
	cluster timelineCluster
	active  bool
}

func drawTimelineCanvas(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	pt.Clip(r, sunbeam.RadiusLG, func() {
		drawTimelineGrid(pt, r, d)
		drawTimelineRuler(pt, r, d)
		if d.state.expanded {
			drawTimelineZoneLane(pt, r, d)
		}
		drawTimelineEventLane(pt, r, d)
		drawTimelinePlayhead(pt, r, d)
	})
}

func drawTimelineGrid(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	pt.Line(r.X, r.Y+l.rulerH, r.X+r.W, r.Y+l.rulerH, sunbeam.SpaceHairline, p.Border)
	if d.state.expanded {
		pt.Line(r.X, r.Y+l.eventsY, r.X+r.W, r.Y+l.eventsY, sunbeam.SpaceHairline, p.Border)
		pt.Line(r.X+l.headerWidth, r.Y, r.X+l.headerWidth, r.Y+r.H, sunbeam.SpaceHairline, p.Border)
		pt.Text(r.X+10, r.Y+4, "Time", 11, p.MutedForeground)
		pt.Text(r.X+10, r.Y+l.zonesY+6, "Zones", 11, p.MutedForeground)
		pt.Text(r.X+10, r.Y+l.eventsY+9, "Events", 11, p.MutedForeground)
	}
}

func drawTimelineRuler(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	if !d.state.expanded {
		band := ui.Rect{X: r.X + l.trackLeft, Y: r.Y, W: l.trackWidth, H: l.rulerH}
		drawPhaseBands(pt, band, d)
	}
	for _, tick := range computeTimelineTicks(d.props.Duration, l.trackWidth) {
		tx := r.X + l.trackLeft + timelineXForTime(tick.Time, d.props.Duration, l.trackWidth)
		tickH := float32(4)
		if tick.Major {
			tickH = 7
			if tx+34 < r.X+r.W {
				pt.Text(tx+3, r.Y+3, tick.Label, 10.5, p.MutedForeground)
			}
		}
		pt.Line(tx, r.Y+l.rulerH-tickH, tx, r.Y+l.rulerH, sunbeam.SpaceHairline, p.Faint)
	}
}

func drawTimelineZoneLane(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	l := d.layout
	band := ui.Rect{X: r.X + l.trackLeft, Y: r.Y + l.zonesY, W: l.trackWidth, H: l.zonesH}
	drawPhaseBands(pt, band, d)
}

func drawPhaseBands(pt *ui.Painter, band ui.Rect, d timelineDrawArgs) {
	p := d.palette
	for _, span := range d.props.Phases {
		sx := band.X + timelineXForTime(span.Start, d.props.Duration, band.W)
		ex := band.X + timelineXForTime(span.End, d.props.Duration, band.W)
		if ex-sx < 2 {
			continue
		}
		fill := p.ArtBar
		if span.Index%2 == 1 {
			fill = p.ArtBarStrong.Alpha(0.55)
		}
		pt.Fill(ui.Rect{X: sx, Y: band.Y + 1, W: ex - sx - 1, H: band.H - 2}, fill, 3)
		if d.state.expanded && ex-sx >= 24 {
			pt.Text(sx+5, band.Y+6, span.Label, 10.5, p.MutedForeground)
		}
	}
}

func drawTimelineEventLane(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	railY := r.Y + l.eventsY + l.eventsH/2
	trackX := r.X + l.trackLeft
	pt.Fill(ui.Rect{X: trackX, Y: railY - 2, W: l.trackWidth, H: 4}, p.FlatFace, 2)
	progW := timelineXForTime(d.position, d.props.Duration, l.trackWidth)
	pt.Fill(ui.Rect{X: trackX, Y: railY - 2, W: progW, H: 4}, p.ArtBarStrong, 2)
	for i, cluster := range d.clusters {
		active := i == d.hoveredIdx || (d.state.popoverOpen && d.state.activeKey == clusterKey(cluster))
		drawTimelineCluster(pt, timelineClusterDraw{trackX + cluster.X, railY, p, cluster, active})
	}
}

func drawTimelinePlayhead(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	l := d.layout
	px := r.X + l.trackLeft + timelineXForTime(d.position, d.props.Duration, l.trackWidth)
	ink := d.palette.Foreground
	pt.Line(px, r.Y, px, r.Y+r.H, 2, ink)
	head := new(ui.Path)
	head.MoveTo(px-4, r.Y)
	head.LineTo(px+4, r.Y)
	head.LineTo(px, r.Y+5)
	pt.FillPath(head.Close(), ink)
}

func drawTimelineCluster(pt *ui.Painter, d timelineClusterDraw) {
	tint := timelineMarkerColor(d.palette, d.cluster.PrimaryKind)
	if len(d.cluster.Markers) > 1 {
		drawTimelineClusterCapsule(pt, d, tint)
		return
	}
	drawSingleTimelineMarker(pt, d, tint)
}

func drawTimelineClusterCapsule(pt *ui.Painter, d timelineClusterDraw, tint ui.Color) {
	label := fmt.Sprintf("%d", len(d.cluster.Markers))
	w := max(float32(22), float32(14+len(label)*6))
	const h float32 = 18
	rect := ui.Rect{X: d.cx - w/2, Y: d.cy - h/2, W: w, H: h}
	fill := d.palette.Secondary
	if d.active {
		fill = d.palette.FlatFacePressed
	}
	pt.Fill(rect, fill, h/2)
	pt.Stroke(rect, tint, h/2, 1)
	pt.Text(rect.X+6, rect.Y+2, label, 10.5, d.palette.Foreground)
}

func drawSingleTimelineMarker(pt *ui.Painter, d timelineClusterDraw, tint ui.Color) {
	if d.active {
		pt.Fill(ui.Rect{X: d.cx - 8, Y: d.cy - 8, W: 16, H: 16}, d.palette.FlatFaceHover, 8)
	}
	switch d.cluster.PrimaryKind {
	case timelineKindDanger:
		tri := new(ui.Path)
		tri.MoveTo(d.cx, d.cy-5)
		tri.LineTo(d.cx+5, d.cy+4)
		tri.LineTo(d.cx-5, d.cy+4)
		pt.FillPath(tri.Close(), tint)
	case timelineKindWarning:
		dia := new(ui.Path)
		dia.MoveTo(d.cx, d.cy-5)
		dia.LineTo(d.cx+5, d.cy)
		dia.LineTo(d.cx, d.cy+5)
		dia.LineTo(d.cx-5, d.cy)
		pt.FillPath(dia.Close(), tint)
	default:
		pt.Fill(ui.Rect{X: d.cx - 4, Y: d.cy - 4, W: 8, H: 8}, tint, 4)
	}
}

func timelineMarkerColor(p *sunbeam.Palette, kind timelineMarkerKind) ui.Color {
	const semanticTint = 0.25
	switch kind {
	case timelineKindSuccess:
		return p.Success.Mix(p.Foreground, semanticTint)
	case timelineKindDanger:
		return p.Danger.Mix(p.Foreground, semanticTint)
	case timelineKindWarning:
		return p.AccentForeground
	case timelineKindInfo:
		return p.Foreground
	default:
		return p.MutedForeground
	}
}
