//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

const (
	desktopCaptionHeight = 8 * sunbeam.SpaceUnit
	captionButtonWidth   = 12 * sunbeam.SpaceUnit
	captionGlyphSize     = 3 * sunbeam.SpaceUnit
)

type captionGlyph func(*ui.Painter, ui.Rect, ui.Color)

func (a *app) caption(c *ui.Context) {
	label, glyph := locales.MaximizeWindow(), captionGlyph(drawMaximize)
	if a.window.IsMaximized() {
		label, glyph = locales.RestoreWindow(), drawRestore
	}
	// Keep the window controls above in-app dialogs, like a system caption.
	ui.Overlay(c, func() {
		ui.Row(c).Absolute().Top(0).Left(0).Right(0).Height(desktopCaptionHeight).
			Background(sunbeam.Colors(c).Background).Children(func() {
			ui.Box(c).Grow(1).FillHeight().DragWindow()
			if captionButton(c.Key("minimize"), locales.MinimizeWindow(), drawMinimize).Clicked() {
				a.window.Minimize()
			}
			if captionButton(c.Key("maximize"), label, glyph).MaximizeButton().Clicked() {
				a.window.ToggleMaximize()
			}
			if captionButton(c.Key("close"), locales.CloseWindow(), drawClose).Clicked() {
				a.window.Close()
			}
		})
	})
}

func captionButton(c *ui.Context, label string, glyph captionGlyph) ui.Element {
	palette := sunbeam.Colors(c)
	button := ui.ButtonBase(c).Width(captionButtonWidth).FillHeight().Shrink(0).Center().
		FocusRing(true).FocusRingOffset(-sunbeam.SpaceHairline).Label(label)
	switch {
	case button.Pressed():
		button.Background(palette.FlatFacePressed)
	case button.Hovered():
		button.Background(palette.FlatFaceHover)
	}
	button.Children(func() {
		ui.Box(c).Size(captionGlyphSize, captionGlyphSize).PassThrough().
			Draw(func(p *ui.Painter, bounds ui.Rect) { glyph(p, bounds, palette.Foreground) })
	})
	return sunbeam.Tooltip(button, label)
}

func drawMinimize(p *ui.Painter, r ui.Rect, ink ui.Color) {
	y := r.Y + r.H/2
	p.Line(r.X, y, r.X+r.W, y, sunbeam.SpaceHairline, ink)
}

func drawMaximize(p *ui.Painter, r ui.Rect, ink ui.Color) {
	p.Stroke(r, ink, 0, sunbeam.SpaceHairline)
}

func drawRestore(p *ui.Painter, r ui.Rect, ink ui.Color) {
	offset := sunbeam.SpaceUnit / 2
	front := ui.Rect{X: r.X, Y: r.Y + offset, W: r.W - offset, H: r.H - offset}
	p.Stroke(front, ink, 0, sunbeam.SpaceHairline)
	right := r.X + r.W
	p.Line(r.X+offset, r.Y, right, r.Y, sunbeam.SpaceHairline, ink)
	p.Line(right, r.Y, right, r.Y+r.H-offset, sunbeam.SpaceHairline, ink)
}

func drawClose(p *ui.Painter, r ui.Rect, ink ui.Color) {
	p.Line(r.X, r.Y, r.X+r.W, r.Y+r.H, sunbeam.SpaceHairline, ink)
	p.Line(r.X+r.W, r.Y, r.X, r.Y+r.H, sunbeam.SpaceHairline, ink)
}
