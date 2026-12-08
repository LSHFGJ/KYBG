//go:build windows

package desktop

import (
	"math"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/ui"

	locales "github.com/LSHFGJ/KYBG/internal/desktop/locales"
)

const starColumnID = "starred"

func reviewStarCell(c *ui.Context, starred bool, toggleStar func()) ui.Element {
	const controlSize = 6 * sunbeam.SpaceUnit
	toggle := ui.ToggleBase(c, &starred).Size(controlSize, controlSize).Radius(controlSize / 2).Cursor(ui.CursorPointer).Label(locales.StarThisGame())
	palette := sunbeam.Colors(c)
	if toggle.Hovered() {
		toggle.Background(palette.FlatFaceHover)
	}
	toggle.Draw(func(p *ui.Painter, bounds ui.Rect) {
		shape := starPath(bounds)
		if starred {
			p.FillPath(shape, palette.Primary)
		} else {
			p.StrokePath(shape, 1.5*sunbeam.SpaceHairline, palette.Primary)
		}
	})
	if toggle.Changed() {
		toggleStar()
	}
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
