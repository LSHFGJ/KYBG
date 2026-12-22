//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

// Lucide Upload glyph, matching the rest of the Sunbeam icon set.
var reviewImportIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5"/><path d="M12 3v12"/></svg>`))

var reviewImportJSONIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M10 11c-2 0-1 3-3 4 2 1 1 4 3 4m4-8c2 0 1 3 3 4-2 1-1 4-3 4"/></svg>`))

var reviewImportMatchIDIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 9h16M4 15h16M10 3 8 21M16 3l-2 18"/></svg>`))

func (a *app) reviewImportButton(c *ui.Context) {
	r := &a.review
	label := locales.ImportTelemetry()
	trigger := sunbeam.Menu(c, &r.importMenu, "", func(menu sunbeam.MenuBuilder) {
		json := reviewImportMenuItem(c, menu, reviewImportSource{locales.FromTelemetryJSON(), reviewImportJSONIcon})
		if json.Clicked() {
			openReviewImportDialog(r, true)
		}
		matchID := reviewImportMenuItem(c, menu, reviewImportSource{locales.FromTelemetryMatchID(), reviewImportMatchIDIcon})
		if matchID.Clicked() {
			openReviewImportDialog(r, false)
		}
		menuBounds := expandMenuBounds(unionRects(json.Bounds(), matchID.Bounds()), reviewMenuMinWidth)
		r.importMenuBounds = syncFloatingOverlayBounds(c, r.importMenu, menuBounds)
	}).Size(reviewSettingsSize, reviewSettingsSize).Padding(0).Gap(0).Label(label).Tooltip(label)
	if !r.importMenu {
		r.importMenuBounds = ui.Rect{}
	}
	reviewFooterIconStyle(c, trigger)
	trigger.Children(func() {
		ui.Icon(c, reviewImportIcon).Size(reviewFooterIconSize, reviewFooterIconSize).PassThrough().AccessHidden(true)
	})
}

type reviewImportSource struct {
	label string
	icon  *ui.SVG
}

func reviewImportMenuItem(c *ui.Context, menu sunbeam.MenuBuilder, source reviewImportSource) ui.Element {
	const iconSize = 3.5 * sunbeam.SpaceUnit
	return menu.Item("").Label(source.label).Gap(0).Children(func() {
		ui.Row(c).Gap(sunbeam.SpaceTileInset).AlignItems(ui.Center).PassThrough().Children(func() {
			ui.Icon(c, source.icon).Size(iconSize, iconSize).PassThrough().AccessHidden(true)
			ui.Text(c, source.label).SingleLine().FontSize(sunbeam.TypeBodySM.Size)
		})
	})
}

func (a *app) reviewImportDialog(c *ui.Context) {
	r := &a.review
	if !r.importOpen {
		return
	}
	title := locales.FromTelemetryMatchID()
	sourceKey := "import-match-id"
	sourceLabel := locales.MatchID()
	sourceValue := &r.matchID
	if r.importLocal {
		title = locales.FromTelemetryJSON()
		sourceKey = "import-telemetry-path"
		sourceLabel = locales.TelemetryPath()
		sourceValue = &r.path
	}
	sunbeam.Dialog(c, &r.importOpen, title, func() {
		if !a.canImportReview() {
			reviewMuted(c, locales.ChooseRecordingForImport())
			ui.Row(c).Justify(ui.End).Children(func() {
				if sunbeam.Button(c, locales.Close()).Clicked() {
					r.importOpen = false
				}
			})
			return
		}
		a.reviewImportField(c.Key(sourceKey), sourceLabel, sourceValue)
		a.reviewImportField(c.Key("import-player"), locales.PlayerName(), &r.player)
		if r.message != "" {
			reviewMuted(c, r.message)
		}
		ui.Row(c).Gap(reviewGap).Justify(ui.End).Children(func() {
			if sunbeam.Button(c, locales.Cancel()).Clicked() {
				r.importOpen = false
			}
			if sunbeam.PrimaryButton(c, locales.ImportTelemetry()).Disabled(r.busy).Clicked() {
				a.importReview(r.importLocal)
			}
		})
	})
}

func openReviewImportDialog(r *reviewState, local bool) {
	r.importMenu = false
	r.importLocal = local
	r.path = ""
	r.matchID = ""
	r.message = ""
	r.importOpen = true
}

func (a *app) reviewImportField(c *ui.Context, label string, value *string) {
	ui.Field(c, label, func() {
		if sunbeam.TextInput(c, value, "").FillWidth().Label(label).Disabled(a.review.busy).Changed() {
			a.review.message = ""
		}
	})
}
