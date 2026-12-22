//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/ui"
)

const reviewMenuMinWidth float32 = 44 * sunbeam.SpaceUnit // 176 DIP (Sunbeam popupLayer MinWidth)

func floatingPopoverOverlaps(r *reviewState, viewportBounds ui.Rect) bool {
	overlays := [6]struct {
		open   bool
		bounds ui.Rect
	}{
		{r.recorderStatusOpen, r.recorderStatusBounds},
		{r.titleNoticeOpen, r.titleNoticeBounds},
		{r.importMenu, r.importMenuBounds},
		{r.accountMenu, r.accountMenuBounds},
		{r.previewMenuOpen, r.previewMenuBounds},
		{r.timeline.popoverOpen, r.timeline.popoverBounds},
	}
	for _, overlay := range overlays {
		if overlay.open && map3dRectsOverlap(overlay.bounds, viewportBounds) {
			return true
		}
	}
	return false
}

func map3dRectsOverlap(a, b ui.Rect) bool {
	if a.W <= 0 || a.H <= 0 || b.W <= 0 || b.H <= 0 {
		return false
	}
	return a.X < b.X+b.W && a.X+a.W > b.X && a.Y < b.Y+b.H && a.Y+a.H > b.Y
}

func syncFloatingOverlayBounds(c *ui.Context, open bool, bounds ui.Rect) ui.Rect {
	if !open {
		return ui.Rect{}
	}
	if bounds.W <= 0 || bounds.H <= 0 {
		// Bounds come from the previous frame; re-render once after first layout.
		c.Invalidate()
	}
	return bounds
}

func unionRects(a, b ui.Rect) ui.Rect {
	if a.W <= 0 || a.H <= 0 {
		return b
	}
	if b.W <= 0 || b.H <= 0 {
		return a
	}
	x0 := min(a.X, b.X)
	y0 := min(a.Y, b.Y)
	x1 := max(a.X+a.W, b.X+b.W)
	y1 := max(a.Y+a.H, b.Y+b.H)
	return ui.Rect{X: x0, Y: y0, W: x1 - x0, H: y1 - y0}
}

func expandMenuBounds(bounds ui.Rect, minWidth float32) ui.Rect {
	if bounds.W <= 0 || bounds.H <= 0 {
		return ui.Rect{}
	}
	const inset = sunbeam.SpaceUnit // Sunbeam popupInset (4 DIP)
	out := ui.Rect{
		X: bounds.X - inset,
		Y: bounds.Y - inset,
		W: bounds.W + 2*inset,
		H: bounds.H + 2*inset,
	}
	if out.W < minWidth {
		out.X = max(0, out.X+out.W-minWidth)
		out.W = minWidth
	}
	return out
}
