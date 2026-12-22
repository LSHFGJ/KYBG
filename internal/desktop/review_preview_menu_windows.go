//go:build windows

package desktop

import (
	"sync"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo"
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

func (a *app) attachVideoContextMenu(c *ui.Context, surface ui.Element) {
	r := &a.review
	r.previewMenuOpen = false
	r.previewMenuBounds = ui.Rect{}
	if r.selected.ID == "" {
		return
	}
	p := sunbeam.Colors(c)
	surface.PopoverMenu(func(m *ui.Menu) {
		item := m.Item(locales.OpenSeparatePlayer()).
			Disabled(r.selected.ID == "" || r.busy)
		if icon := reviewOpenPlayerMenuIcon(); icon != nil {
			item.Icon(icon).IconColor(p.MutedForeground)
		}
		if item.Chosen() {
			if r.preview.player != nil {
				r.preview.player.Pause()
			}
			a.openReviewInDefaultPlayer()
		}
	}, ui.PopoverMenuOptions{
		Panel: func(panel ui.Element) {
			sunbeam.PanelSurface(c, panel)
			panel.Radius(sunbeam.RadiusXL).Padding(sunbeam.SpaceUnit).Gap(2).MinWidth(reviewMenuMinWidth)
			r.previewMenuOpen = true
			r.previewMenuBounds = syncFloatingOverlayBounds(c, true, panel.Bounds())
		},
		Item: func(item ui.Element) {
			item.Height(8 * sunbeam.SpaceUnit).PaddingX(2.5 * sunbeam.SpaceUnit).
				Radius(sunbeam.RadiusLG).Cursor(ui.CursorDefault).TextColor(p.Foreground)
			if item.Highlighted() {
				item.Background(p.FlatFaceHover)
			}
		},
	})
}
