//go:build windows

package desktop

import (
	"fmt"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	s "github.com/egoist/mygo/style"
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

const timelineLabelPadX float32 = 3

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
	drawPhaseBands(pt, r, d)
	timeBandY := r.Y + timelineZoneBandHeight
	timeBandH := l.rulerH - timelineZoneBandHeight
	labelStyle := s.Of(s.FontSize(10))
	for _, tick := range computeTimelineTicks(d.props.Duration, l.trackWidth) {
		tx := r.X + l.trackLeft + timelineXForTime(tick.Time, d.props.Duration, l.trackWidth)
		tickH := float32(3.5)
		if tick.Major {
			tickH = 5.5
			if tx+34 < r.X+r.W {
				layout := pt.ShapeText(tick.Label, labelStyle, 0)
				pt.Text(layout, tx+timelineLabelPadX, timeBandY+(timeBandH-layout.Height)/2+0.5, p.MutedForeground)
			}
		}
		pt.Line(tx, r.Y+l.rulerH-tickH, tx, r.Y+l.rulerH, sunbeam.SpaceHairline, p.Faint)
	}
}

func drawPhaseBands(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	totalZones := countColoredZones(d.props.Phases)
	activeZone, hasActive := activeTimelinePhase(d.props.Phases, d.position)
	coloredIdx := 0
	for i, span := range d.props.Phases {
		sx, ex := phaseBandEdges(r, d, i)
		w := ex - sx
		if i < len(d.props.Phases)-1 {
			w--
		}
		zoneFill, timeWash, labelInk := computePhaseColors(p, phaseColorInput{span.Index, coloredIdx, totalZones})
		if span.Index > 0 {
			coloredIdx++
		}
		if w < 2 {
			continue
		}
		if hasActive && span.Index == activeZone.Index {
			labelInk = p.Foreground
		}
		if zoneFill.A > 0 {
			pt.Fill(ui.Rect{X: sx, Y: r.Y, W: w, H: timelineZoneBandHeight}, zoneFill, 0)
			pt.Fill(ui.Rect{X: sx, Y: r.Y + timelineZoneBandHeight, W: w, H: l.rulerH - timelineZoneBandHeight}, timeWash, 0)
		}
		labelBox := ui.Rect{X: sx, Y: r.Y, W: w, H: timelineZoneBandHeight}
		if i == 0 {
			labelBox.X = r.X + l.trackLeft
			labelBox.W = max(0, sx+w-labelBox.X)
		}
		drawZoneBandLabel(pt, zoneLabelSpec{labelBox, span.Index, labelInk})
	}
}

func phaseBandEdges(r ui.Rect, d timelineDrawArgs, index int) (float32, float32) {
	l, span := d.layout, d.props.Phases[index]
	sx := r.X + l.trackLeft + timelineXForTime(span.Start, d.props.Duration, l.trackWidth)
	ex := r.X + l.trackLeft + timelineXForTime(span.End, d.props.Duration, l.trackWidth)
	if index == 0 {
		sx = r.X
	}
	if index == len(d.props.Phases)-1 {
		ex = r.X + r.W
	}
	return sx, ex
}

type zoneLabelSpec struct {
	box   ui.Rect
	phase int
	color s.Color
}

func drawZoneBandLabel(pt *ui.Painter, spec zoneLabelSpec) {
	const fontSize float32 = 9.5
	labelStyle := s.Of(s.FontSize(fontSize))
	for _, text := range zoneLabelCandidates(spec.phase) {
		layout := pt.ShapeText(text, labelStyle, 0)
		// All-caps labels carry no descenders; offset slightly down to center cap height optically.
		textY := spec.box.Y + (spec.box.H-layout.Height)/2 + fontSize*0.14
		padX := timelineLabelPadX
		if layout.Width+2*padX <= spec.box.W {
			pt.Text(layout, spec.box.X+padX, textY, spec.color)
			return
		}
		if layout.Width+2 <= spec.box.W {
			pt.Text(layout, spec.box.X+(spec.box.W-layout.Width)/2, textY, spec.color)
			return
		}
	}
}

func drawTimelinePhaseGuides(pt *ui.Painter, r ui.Rect, d timelineDrawArgs) {
	p, l := d.palette, d.layout
	rulerSep := p.Border
	laneGuide := p.Info.Alpha(0.14)
	if p.Background.R < 128 {
		rulerSep = p.Info.Mix(p.Foreground, 0.25).Alpha(0.32)
		laneGuide = p.Info.Mix(p.Foreground, 0.25).Alpha(0.16)
	}
	for _, span := range d.props.Phases {
		if span.Start <= 0 {
			continue
		}
		sx := r.X + l.trackLeft + timelineXForTime(span.Start, d.props.Duration, l.trackWidth)
		pt.Line(sx, r.Y, sx, r.Y+l.rulerH, sunbeam.SpaceHairline, rulerSep)
		pt.Line(sx, r.Y+l.rulerH, sx, r.Y+r.H, sunbeam.SpaceHairline, laneGuide)
	}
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
		layout := pt.ShapeText(in.lane.Label, s.Of(s.FontSize(9.5)), 0)
		pt.Text(layout, in.rect.X+timelineTrackPadX, in.rect.Y+2, labelColor)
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

func drawTimelineClusterCapsule(pt *ui.Painter, d timelineClusterDraw, tint s.Color) {
	label := fmt.Sprintf("%d", len(d.cluster.Markers))
	const fontSize float32 = 10.5
	layout := pt.ShapeText(label, s.Of(s.FontSize(fontSize)), 0)
	w := max(float32(20), layout.Width+12)
	const h float32 = 18
	rect := ui.Rect{X: d.cx - w/2, Y: d.cy - h/2, W: w, H: h}
	fill := d.palette.Secondary
	if d.active {
		fill = d.palette.FlatFacePressed
	}
	pt.Fill(rect, fill, h/2)
	pt.Border(rect, tint, 1, h/2)
	pt.Text(layout, rect.X+(rect.W-layout.Width)/2, rect.Y+(rect.H-layout.Height)/2, d.palette.Foreground)
}

func drawSingleTimelineMarker(pt *ui.Painter, d timelineClusterDraw, tint s.Color) {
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

func timelineMarkerColor(p *sunbeam.Palette, kind timelineMarkerKind) s.Color {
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
