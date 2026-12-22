//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

// Lucide External Link glyph for the preview context menu.
var reviewOpenPlayerIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>`))

func (a *app) openPreviewContextMenuFromMap3D(viewportBounds ui.Rect, px, py int) {
	r := &a.review
	if r.selected.ID == "" || r.busy {
		return
	}
	scale := map3dWindowScale(a.window.NativeHandle())
	if scale <= 0 {
		scale = 1
	}
	dipX := viewportBounds.X - r.previewOrigin.X + float32(float64(px)/scale)
	dipY := viewportBounds.Y - r.previewOrigin.Y + float32(float64(py)/scale)
	r.previewMenuPos = ui.Point{X: max(0, dipX), Y: max(0, dipY)}
	r.previewMenuOpen = true
	a.window.Invalidate()
}

func (a *app) reviewPreviewContextMenu(c *ui.Context, anchor ui.Element) {
	r := &a.review
	if b := anchor.Bounds(); b.W > 0 && b.H > 0 {
		r.previewOrigin = ui.Point{X: b.X, Y: b.Y}
	}
	if !r.previewMenuOpen || r.selected.ID == "" {
		r.previewMenuOpen = false
		r.previewMenuBounds = ui.Rect{}
		return
	}
	panel := ui.PopoverBase(c, anchor, &r.previewMenuOpen, func(panel ui.Element) {
		panel.AttachTo(anchor, ui.AnchorTopStart, ui.AnchorTopStart).
			Margin(max(0, r.previewMenuPos.Y), 0, 0, max(0, r.previewMenuPos.X)).
			Padding(sunbeam.SpaceUnit).MinWidth(reviewMenuMinWidth)
		sunbeam.PanelSurface(c, panel)
		panel.Radius(sunbeam.RadiusXL).Children(func() {
			sunbeam.Layer(sunbeam.Raised, func() {
				a.reviewPreviewMenuItems(c)
			})
		})
	})
	if panel.Dismissed() || r.settingsOpen || r.importOpen {
		r.previewMenuOpen = false
		r.previewMenuBounds = ui.Rect{}
		return
	}
	r.previewMenuBounds = syncFloatingOverlayBounds(c, r.previewMenuOpen, panel.Bounds())
}

func (a *app) reviewPreviewMenuItems(c *ui.Context) {
	r := &a.review
	p := sunbeam.Colors(c)
	label := locales.OpenSeparatePlayer()
	item := ui.ButtonBase(c).FillWidth().Height(8 * sunbeam.SpaceUnit).PaddingX(2.5 * sunbeam.SpaceUnit).
		Radius(sunbeam.RadiusLG).Row().AlignItems(ui.Center).Gap(sunbeam.SpaceTileInset).
		Cursor(ui.CursorPointer).Label(label).Disabled(r.selected.ID == "" || r.busy)
	if item.Hovered() {
		item.Background(p.FlatFaceHover)
	}
	item.Children(func() {
		ui.Icon(c, reviewOpenPlayerIcon).Size(3.5*sunbeam.SpaceUnit, 3.5*sunbeam.SpaceUnit).
			TextColor(p.MutedForeground).PassThrough().AccessHidden(true)
		ui.Text(c, label).SingleLine().FontSize(sunbeam.TypeBodySM.Size).TextColor(p.Foreground)
	})
	if item.Clicked() {
		r.previewMenuOpen = false
		r.previewMenuBounds = ui.Rect{}
		if r.preview.player != nil {
			r.preview.player.Pause()
		}
		a.openReviewInDefaultPlayer()
	}
}
