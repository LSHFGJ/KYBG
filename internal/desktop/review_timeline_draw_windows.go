//go:build windows

package desktop

import (
	"fmt"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/ui"
)

type timelineDrawArgs struct {
	palette      *sunbeam.Palette
	layout       timelineLayout
	props        reviewTimelineProps
	lanes        []timelineLane
	laneClusters [][]timelineCluster
	position     time.Duration
	hit          timelineHoverHit
	state        *reviewTimelineState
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
		drawTimelineRuler(pt, r, d)
		drawTimelinePhaseGuides(pt, r, d)
		pt.Line(r.X, r.Y+d.layout.rulerH, r.X+r.W, r.Y+d.layout.rulerH, sunbeam.SpaceHairline, d.palette.Border)
		drawTimelineLanes(pt, r, d)
		drawTimelinePlayhead(pt, r, d)
	})
}

func drawTimelineRuler(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	band := ui.Rect{X: r.X + l.trackLeft, Y: r.Y, W: l.trackWidth, H: l.rulerH}
	drawPhaseBands(pt, band, d)
	timeBandY := r.Y + timelineZoneBandHeight
	timeBandH := l.rulerH - timelineZoneBandHeight
	for _, tick := range computeTimelineTicks(d.props.Duration, l.trackWidth) {
		tx := r.X + l.trackLeft + timelineXForTime(tick.Time, d.props.Duration, l.trackWidth)
		tickH := float32(3.5)
		if tick.Major {
			tickH = 5.5
			if tx+34 < r.X+r.W {
				_, th := pt.MeasureText(0, ui.Span{Text: tick.Label, Size: 10})
				pt.Text(tx+3, timeBandY+(timeBandH-th)/2, tick.Label, 10, p.MutedForeground)
			}
		}
		pt.Line(tx, r.Y+l.rulerH-tickH, tx, r.Y+l.rulerH, sunbeam.SpaceHairline, p.Faint)
	}
}

func drawPhaseBands(pt *ui.Painter, band ui.Rect, d timelineDrawArgs) {
	p := d.palette
	total := len(d.props.Phases)
	activeZone, hasActive := activeTimelinePhase(d.props.Phases, d.position)
	for i, span := range d.props.Phases {
		sx := band.X + timelineXForTime(span.Start, d.props.Duration, band.W)
		ex := band.X + timelineXForTime(span.End, d.props.Duration, band.W)
		w := ex - sx - 1
		if w < 2 {
			continue
		}
		zoneFill, timeWash, topBar, labelInk := timelinePhaseColors(p, i, total)
		if hasActive && span.Index == activeZone.Index {
			topBar = p.Info.Mix(p.Foreground, 0.55)
			labelInk = p.Foreground
		}
		pt.Fill(ui.Rect{X: sx, Y: band.Y, W: w, H: timelineZoneBandHeight}, zoneFill, 0)
		pt.Fill(ui.Rect{X: sx, Y: band.Y + timelineZoneBandHeight, W: w, H: band.H - timelineZoneBandHeight}, timeWash, 0)
		pt.Fill(ui.Rect{X: sx, Y: band.Y, W: w, H: 2}, topBar, 0)
		drawZoneBandLabel(pt, zoneLabelSpec{ui.Rect{X: sx, Y: band.Y + 2, W: w, H: timelineZoneBandHeight - 2}, span.Index, labelInk})
	}
}

type zoneLabelSpec struct {
	box   ui.Rect
	phase int
	color ui.Color
}

func zoneLabelCandidates(phase int) [3]string {
	return [3]string{
		fmt.Sprintf("ZONE %d", phase),
		fmt.Sprintf("Z%d", phase),
		fmt.Sprintf("%d", phase),
	}
}

func drawZoneBandLabel(pt *ui.Painter, spec zoneLabelSpec) {
	const fontSize float32 = 9.5
	for _, text := range zoneLabelCandidates(spec.phase) {
		tw, th := pt.MeasureText(0, ui.Span{Text: text, Size: fontSize})
		padX := float32(4)
		if tw+2*padX <= spec.box.W {
			pt.Text(spec.box.X+padX, spec.box.Y+(spec.box.H-th)/2, text, fontSize, spec.color)
			return
		}
		if tw+2 <= spec.box.W {
			pt.Text(spec.box.X+(spec.box.W-tw)/2, spec.box.Y+(spec.box.H-th)/2, text, fontSize, spec.color)
			return
		}
	}
}

func drawTimelinePhaseGuides(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	rulerSep := p.Info.Alpha(0.32)
	laneGuide := p.Info.Alpha(0.16)
	if p.Background.R < 128 {
		base := p.Info.Mix(p.Foreground, 0.30)
		rulerSep = base.Alpha(0.38)
		laneGuide = base.Alpha(0.18)
	}
	for _, span := range d.props.Phases {
		sx := r.X + l.trackLeft + timelineXForTime(span.Start, d.props.Duration, l.trackWidth)
		pt.Line(sx, r.Y, sx, r.Y+l.rulerH, sunbeam.SpaceHairline, rulerSep)
		pt.Line(sx, r.Y+l.rulerH, sx, r.Y+r.H, sunbeam.SpaceHairline, laneGuide)
	}
}

func timelinePhaseColors(p *sunbeam.Palette, index, total int) (zoneFill, timeWash, topBar, label ui.Color) {
	t := float32(0.35)
	if total > 1 {
		t = float32(min(max(index, 0), total-1)) / float32(total-1)
	}
	if p.Background.R < 128 {
		base := p.Info.Mix(p.Foreground, 0.36-0.24*t)
		zoneFill = base.Alpha(0.24 + 0.44*t)
		timeWash = base.Alpha(0.06 + 0.18*t)
		topBar = base.Alpha(0.58 + 0.40*t)
		label = p.Info.Mix(p.Foreground, 0.72)
		return zoneFill, timeWash, topBar, label
	}
	zoneFill = p.Info.Alpha(0.14 + 0.36*t)
	timeWash = p.Info.Alpha(0.04 + 0.12*t)
	topBar = p.Info.Alpha(0.45 + 0.50*t)
	label = p.Info.Mix(p.Foreground, 0.48)
	return zoneFill, timeWash, topBar, label
}

type timelineLaneDraw struct {
	rect ui.Rect
	lane timelineLane
	draw timelineDrawArgs
}

func drawTimelineLanes(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	trackX := r.X + l.trackLeft
	multi := len(d.lanes) > 1
	for idx, lane := range d.lanes {
		laneTop := r.Y + l.laneY + float32(idx)*l.laneH
		if idx > 0 {
			pt.Line(r.X, laneTop, r.X+r.W, laneTop, sunbeam.SpaceHairline, p.Border)
		}
		drawTimelineLaneChrome(pt, timelineLaneDraw{ui.Rect{X: r.X, Y: laneTop, W: r.W, H: l.laneH}, lane, d})
		railY := laneTop + l.laneH/2
		if multi {
			railY = laneTop + l.laneH*0.58
		}
		drawTimelineLaneRail(pt, timelineLaneDraw{ui.Rect{X: trackX, Y: railY, W: l.trackWidth, H: 4}, lane, d})
		for ci, cluster := range d.laneClusters[idx] {
			active := (d.hit.lane == idx && d.hit.cluster == ci) ||
				(d.state.popoverOpen && d.state.activeKey == laneClusterKey(idx, cluster))
			drawTimelineCluster(pt, timelineClusterDraw{trackX + cluster.X, railY, p, cluster, active})
		}
	}
}

func drawTimelineLaneChrome(pt *ui.Painter, in timelineLaneDraw) {
	if len(in.draw.lanes) <= 1 {
		return
	}
	p := in.draw.palette
	accent := p.MutedForeground
	labelColor := p.MutedForeground
	if in.lane.Primary {
		accent = p.Foreground
		labelColor = p.Foreground
	}
	pt.Fill(ui.Rect{X: in.rect.X, Y: in.rect.Y + 3, W: 2.5, H: in.rect.H - 6}, accent, 1)
	if in.lane.Label != "" {
		pt.Text(in.rect.X+timelineTrackPadX, in.rect.Y+2, in.lane.Label, 9.5, labelColor)
	}
}

func drawTimelineLaneRail(pt *ui.Painter, in timelineLaneDraw) {
	p, d := in.draw.palette, in.draw
	pt.Fill(ui.Rect{X: in.rect.X, Y: in.rect.Y - 2, W: in.rect.W, H: in.rect.H}, p.FlatFace, 2)
	aliveEnd := in.lane.AliveEnd
	if aliveEnd <= 0 || aliveEnd > d.props.Duration {
		aliveEnd = d.props.Duration
	}
	if len(d.lanes) > 1 {
		aliveW := timelineXForTime(aliveEnd, d.props.Duration, in.rect.W)
		pt.Fill(ui.Rect{X: in.rect.X, Y: in.rect.Y - 2, W: aliveW, H: in.rect.H}, p.ArtBar, 2)
	}
	progTime := min(d.position, aliveEnd)
	progW := timelineXForTime(progTime, d.props.Duration, in.rect.W)
	pt.Fill(ui.Rect{X: in.rect.X, Y: in.rect.Y - 2, W: progW, H: in.rect.H}, p.ArtBarStrong, 2)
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
	const fontSize float32 = 10.5
	tw, th := pt.MeasureText(0, ui.Span{Text: label, Size: fontSize})
	w := max(float32(20), tw+12)
	const h float32 = 18
	rect := ui.Rect{X: d.cx - w/2, Y: d.cy - h/2, W: w, H: h}
	fill := d.palette.Secondary
	if d.active {
		fill = d.palette.FlatFacePressed
	}
	pt.Fill(rect, fill, h/2)
	pt.Stroke(rect, tint, h/2, 1)
	pt.Text(rect.X+(rect.W-tw)/2, rect.Y+(rect.H-th)/2, label, fontSize, d.palette.Foreground)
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
