//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

// Lucide Upload glyph, matching the rest of the Sunbeam icon set.
var reviewImportIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/></svg>`))

var reviewImportJSONIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M10 11c-2 0-1 3-3 4 2 1 1 4 3 4m4-8c2 0 1 3 3 4-2 1-1 4-3 4"/></svg>`))

var reviewImportMatchIDIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/></svg>`))

func (a *app) reviewImportButton() {
	c, r := ui.Current(), &a.review
	label := locales.ImportTelemetry()
	trigger := sunbeam.Menu(a.sig.importMenu, "", func(menu sunbeam.MenuBuilder) {
		json := reviewImportMenuItem(menu, reviewImportSource{locales.FromTelemetryJSON(), reviewImportJSONIcon})
		json.OnClick(func() {
			a.openReviewImportDialog(true)
		})
		matchID := reviewImportMenuItem(menu, reviewImportSource{locales.FromTelemetryMatchID(), reviewImportMatchIDIcon})
		matchID.OnClick(func() {
			a.openReviewImportDialog(false)
		})
		menuBounds := expandMenuBounds(unionRects(json.Bounds(), matchID.Bounds()), reviewMenuMinWidth)
		r.importMenuBounds = syncFloatingOverlayBounds(true, menuBounds, func() { c.After(0, a.notifyOverlay) })
	}).Label(label).Tooltip(label).Style(
		s.Width(reviewSettingsSize),
		s.Height(reviewSettingsSize),
		s.Padding(0),
		s.Gap(0),
	)
	reviewFooterIconStyle(trigger)
	trigger.Children(func() {
		ui.Icon(reviewImportIcon).Style(s.Width(reviewFooterIconSize), s.Height(reviewFooterIconSize)).PassThrough(true).AccessHidden(true)
	})
}

type reviewImportSource struct {
	label string
	icon  *ui.SVG
}

type reviewImportSignals struct {
	path    *ui.Signal[string]
	matchID *ui.Signal[string]
	player  *ui.Signal[string]
}

type reviewImportFieldSpec struct {
	key    string
	label  string
	sig    *ui.Signal[string]
	target *string
}

func reviewImportMenuItem(menu sunbeam.MenuBuilder, source reviewImportSource) ui.Element {
	const iconSize = 3.5 * sunbeam.SpaceUnit
	return menu.Item("").Label(source.label).Style(s.Gap(0)).Children(func() {
		ui.Row().Style(s.Gap(sunbeam.SpaceTileInset), s.Align(s.Center)).PassThrough(true).Children(func() {
			ui.Icon(source.icon).Style(s.Width(iconSize), s.Height(iconSize)).PassThrough(true).AccessHidden(true)
			ui.Text(source.label).Style(s.SingleLine(true), s.FontSize(sunbeam.TypeBodySM.Size))
		})
	})
}

func (a *app) reviewImportDialog() {
	sigs := reviewImportSignals{
		path:    ui.NewSignal(a.review.path),
		matchID: ui.NewSignal(a.review.matchID),
		player:  ui.NewSignal(a.review.player),
	}
	a.syncImportSignals(sigs)
	ui.DynamicOn(func() bool {
		_ = a.sig.review.Get()
		return a.review.importLocal
	}, func(local bool) {
		a.renderReviewImportDialog(local, sigs)
	})
}

func (a *app) syncImportSignals(sigs reviewImportSignals) {
	r := &a.review
	type importSnap struct {
		open                  bool
		path, matchID, player string
	}
	ui.Watch(func() importSnap {
		_ = a.sig.review.Get()
		return importSnap{a.sig.importOpen.Get(), r.path, r.matchID, r.player}
	}, func(snap, _ importSnap) {
		syncStringSignal(sigs.path, snap.path)
		syncStringSignal(sigs.matchID, snap.matchID)
		syncStringSignal(sigs.player, snap.player)
	})
}

func syncStringSignal(sig *ui.Signal[string], value string) {
	if sig.Peek() != value {
		sig.Set(value)
	}
}

func (a *app) renderReviewImportDialog(local bool, sigs reviewImportSignals) {
	title := locales.FromTelemetryMatchID()
	spec := reviewImportFieldSpec{"import-match-id", locales.MatchID(), sigs.matchID, &a.review.matchID}
	if local {
		title = locales.FromTelemetryJSON()
		spec = reviewImportFieldSpec{"import-telemetry-path", locales.TelemetryPath(), sigs.path, &a.review.path}
	}
	sunbeam.Dialog(a.sig.importOpen, title, func() {
		ui.Show(func() bool {
			_ = a.sig.review.Get()
			return !a.canImportReview()
		}, a.reviewImportEmptyState, func() {
			a.reviewImportForm(local, spec, sigs.player)
		})
	})
}

func (a *app) reviewImportEmptyState() {
	reviewMuted(locales.ChooseRecordingForImport())
	ui.Row().Style(s.Justify(s.End)).Children(func() {
		sunbeam.Button(locales.Close()).OnClick(func() {
			a.review.importOpen = false
			a.notifyReview()
		})
	})
}

func (a *app) reviewImportForm(local bool, source reviewImportFieldSpec, player *ui.Signal[string]) {
	r := &a.review
	a.reviewImportField(source)
	a.reviewImportField(reviewImportFieldSpec{"import-player-name", locales.PlayerName(), player, &r.player})
	ui.Dynamic(func() {
		_ = a.sig.review.Get()
		if r.message != "" {
			reviewMuted(r.message)
		}
	})
	ui.Row().Style(s.Gap(reviewGap), s.Justify(s.End)).Children(func() {
		sunbeam.Button(locales.Cancel()).OnClick(func() {
			r.importOpen = false
			a.notifyReview()
		})
		sunbeam.PrimaryButton(locales.ImportTelemetry()).Disabled(func() bool {
			_ = a.sig.review.Get()
			return r.busy
		}).OnClick(func() {
			a.importReview(local)
			a.notifyReview()
		})
	})
}

func (a *app) openReviewImportDialog(local bool) {
	r := &a.review
	r.importMenu = false
	r.importLocal = local
	r.path = ""
	r.matchID = ""
	r.message = ""
	r.importOpen = true
	a.notifyReview()
}

func (a *app) reviewImportField(spec reviewImportFieldSpec) {
	ui.Field(spec.label, func() {
		sunbeam.TextInput(spec.sig, "").OnChange(func() {
			*spec.target = spec.sig.Peek()
			a.review.message = ""
			a.notifyReview()
		}).Disabled(func() bool {
			_ = a.sig.review.Get()
			return a.review.busy
		}).Style(s.Width(s.Fill)).Label(spec.label).Key(spec.key)
	})
}
