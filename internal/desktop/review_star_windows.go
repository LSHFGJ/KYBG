//go:build windows

package desktop

import (
	"math"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"

	locales "github.com/LSHFGJ/KYBG/internal/desktop/locales"
)

const starColumnID = "starred"

func reviewStarCell(starred func() bool, toggleStar func()) ui.Element {
	const controlSize = 6 * sunbeam.SpaceUnit
	on := ui.NewSignal(ui.Untrack(starred))
	toggle := ui.ToggleBase(on).Style(
		s.Width(controlSize),
		s.Height(controlSize),
		s.Radius(controlSize/2),
		s.Cursor(s.CursorPointer),
		s.Dynamic(func() s.Attr {
			return s.Hover(s.Background(sunbeam.Colors().FlatFaceHover))
		}),
	).Label(locales.StarThisGame()).OnChange(func() {
		if toggleStar != nil {
			toggleStar()
		}
	})
	ui.Watch(starred, func(v, _ bool) {
		on.Set(v)
	})
	ui.Effect(func() {
		_ = on.Get()
		_ = sunbeam.Colors()
		toggle.Repaint()
	})
	toggle.Draw(func(p *ui.Painter, bounds ui.Rect) {
		palette := sunbeam.Colors()
		shape := starPath(bounds)
		if on.Peek() {
			p.FillPath(shape, palette.Primary)
		} else {
			p.StrokePath(shape, 1.5*sunbeam.SpaceHairline, palette.Primary)
		}
	})
	return sunbeam.Tooltip(toggle, locales.StarThisGame())
}

func starPath(bounds ui.Rect) *ui.Path {
	const points = 10
	const innerRatio = 0.45
	centerX, centerY := bounds.X+bounds.W/2, bounds.Y+bounds.H/2
	radius := sunbeam.TypeLabelMD.Size / 2
	path := new(ui.Path)
	for point := range points {
		y, x := math.Sincos(float64(point)*2*math.Pi/points - math.Pi/2)
		distance := radius
		if point%2 != 0 {
			distance *= innerRatio
		}
		px, py := centerX+float32(x)*distance, centerY+float32(y)*distance
		if point == 0 {
			path.MoveTo(px, py)
		} else {
			path.LineTo(px, py)
		}
	}
	return path.Close()
}
