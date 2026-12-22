//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

// Lucide External Link glyph for the video context menu.
var reviewOpenPlayerSVG = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>`))

func (a *app) attachVideoContextMenu(surface ui.Element) func(ui.PointerEvent) {
	c, r := ui.Current(), &a.review
	open := ui.NewSignal(false)
	pos := ui.NewSignal(ui.Point{})
	onRightClick := func(ev ui.PointerEvent) {
		if ev.Kind == ui.PointerPress && ev.Button == 1 && r.selected.ID != "" {
			pos.Set(ui.Point{X: ev.X, Y: ev.Y})
			open.Set(true)
		}
	}
	surface.OnPointer(onRightClick)
	anchor := ui.Box().Style(
		s.Position(s.Absolute),
		s.Left(func() s.Length { return s.Px(pos.Get().X) }),
		s.Top(func() s.Length { return s.Px(pos.Get().Y) }),
		s.Width(0), s.Height(0),
	).PassThrough(true).AccessHidden(true)
	ui.Watch(open.Get, func(isOpen, _ bool) {
		r.previewMenuOpen = isOpen
		if !isOpen {
			r.previewMenuBounds = ui.Rect{}
		}
		a.notifyOverlay()
	})
	ui.Watch(func() bool {
		return a.sig.settingsOpen.Get() || a.sig.importOpen.Get()
	}, func(modalOpen, _ bool) {
		if modalOpen {
			open.Set(false)
		}
	})
	a.renderVideoContextPopover(c, anchor, open)
	return onRightClick
}

func (a *app) renderVideoContextPopover(c *ui.Context, anchor ui.Element, open *ui.Signal[bool]) {
	r := &a.review
	place := ui.Placement{Side: ui.SideBottom, Align: s.Start}
	ui.PopoverBase(anchor, open, func(panel ui.Element) {
		sunbeam.PanelSurface(panel)
		panel.Role(ui.RoleMenu).Style(
			s.Radius(sunbeam.RadiusXL),
			s.Padding(sunbeam.SpaceUnit),
			s.Gap(2),
			s.MinWidth(reviewMenuMinWidth),
		).Children(func() {
			sunbeam.Layer(sunbeam.Raised, func() {
				a.renderVideoContextOpenItem(open)
			})
		})
		ui.Watch(func() ui.Rect {
			_, _ = panel.Size().Get(), c.Size().Get()
			if !open.Get() {
				return ui.Rect{}
			}
			return panel.Bounds()
		}, func(bounds, _ ui.Rect) {
			r.previewMenuBounds = syncFloatingOverlayBounds(open.Peek(), bounds, a.notifyOverlay)
		})
		ui.OnCleanup(func() {
			r.previewMenuOpen = false
			r.previewMenuBounds = ui.Rect{}
			c.After(0, a.notifyOverlay)
		})
	}, place)
}

func (a *app) renderVideoContextOpenItem(open *ui.Signal[bool]) {
	r := &a.review
	const iconSize = 3.5 * sunbeam.SpaceUnit
	disabled := func() bool {
		_ = a.sig.review.Get()
		return r.selected.ID == "" || r.busy
	}
	label := locales.OpenSeparatePlayer()
	ui.ButtonBase().Role(ui.RoleMenuItem).Label(label).Disabled(disabled).Style(
		s.Width(s.Fill),
		s.Height(8*sunbeam.SpaceUnit),
		s.PaddingX(2.5*sunbeam.SpaceUnit),
		s.Radius(sunbeam.RadiusLG),
		s.Direction(s.Horizontal),
		s.Align(s.Center),
		s.Gap(2*sunbeam.SpaceUnit),
		s.Cursor(s.CursorDefault),
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			return s.Of(
				s.TextColor(p.Foreground),
				s.Hover(s.Background(p.FlatFaceHover)),
				s.Focused(s.Background(p.FlatFaceHover)),
				s.Pressed(s.Background(p.FlatFacePressed)),
				s.Disabled(s.Opacity(0.45)),
			)
		}),
	).OnClick(func() {
		open.Set(false)
		if r.preview.player != nil {
			r.preview.player.Pause()
		}
		a.openReviewInDefaultPlayer()
	}).Children(func() {
		ui.Icon(reviewOpenPlayerSVG).Style(
			s.Width(iconSize), s.Height(iconSize), s.NoShrink(true),
			s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }),
		).PassThrough(true).AccessHidden(true)
		ui.Text(label).Style(s.SingleLine(true), s.FontSize(sunbeam.TypeBodySM.Size)).PassThrough(true)
	})
}
