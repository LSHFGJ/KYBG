//go:build windows

package desktop

import (
	"sync"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

// Lucide External Link glyph for the video context menu.
var reviewOpenPlayerSVG = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>`))

var reviewOpenPlayerMenuIcon = sync.OnceValue(func() *mygo.MenuIcon {
	icon, err := mygo.NewMenuIconSVG(reviewOpenPlayerSVG, true)
	if err != nil {
		return nil
	}
	return icon
})

func (a *app) attachVideoContextMenu(surface ui.Element) {
	c := ui.Current()
	r := &a.review
	surface.PopoverMenu(func(m *ui.Menu) {
		if r.selected.ID == "" {
			return
		}
		p := ui.Untrack(sunbeam.Colors)
		topHighlight := sunbeam.Shadow{X: 0, Y: 1, Color: p.PanelHighlight, Inset: true}
		m.Style(
			s.Radius(sunbeam.RadiusXL),
			s.BorderWidth(sunbeam.SpaceHairline),
			s.BorderColor(p.PanelEdge),
			ui.GradientFill(ui.LinearGradient{From: p.PanelFaceFrom, To: p.PanelFaceTo, Angle: 180}),
			s.Shadow(topHighlight, p.PanelShadow...),
			s.TextColor(p.Foreground),
			s.Padding(sunbeam.SpaceUnit),
			s.Gap(2),
			s.MinWidth(reviewMenuMinWidth),
		)
		m.ItemStyle(
			s.Height(8*sunbeam.SpaceUnit),
			s.PaddingX(2.5*sunbeam.SpaceUnit),
			s.Radius(sunbeam.RadiusLG),
			s.Cursor(s.CursorDefault),
			s.TextColor(p.Foreground),
			s.Hover(s.Background(p.FlatFaceHover)),
		)
		b := surface.LayoutBounds()
		r.previewMenuOpen = true
		r.previewMenuBounds = syncFloatingOverlayBounds(true, ui.Rect{
			X: b.X, Y: b.Y, W: b.W + reviewMenuMinWidth, H: b.H,
		}, nil)
		c.After(0, a.notifyOverlay)
		ui.OnCleanup(func() {
			r.previewMenuOpen = false
			r.previewMenuBounds = ui.Rect{}
			c.After(0, a.notifyOverlay)
		})
		item := m.Item(locales.OpenSeparatePlayer()).
			Disabled(r.selected.ID == "" || r.busy).
			OnClick(func() {
				if r.preview.player != nil {
					r.preview.player.Pause()
				}
				a.openReviewInDefaultPlayer()
			})
		if icon := reviewOpenPlayerMenuIcon(); icon != nil {
			item.Icon(icon).IconColor(p.MutedForeground)
		}
	})
}
