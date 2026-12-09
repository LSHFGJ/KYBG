//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

const (
	reviewGeneralTab = iota
	reviewRecordingTab
	reviewAdvancedTab
)

const reviewSettingsHeight = 140 * sunbeam.SpaceUnit

func (a *app) reviewSettingsButton(c *ui.Context) {
	r := &a.review
	trigger := sunbeam.IconButton(c, reviewSettingsIcon, locales.Settings())
	reviewFooterIconStyle(c, trigger)
	if trigger.Clicked() {
		a.captureForm = formFromSettings(a.currentCaptureSettings())
		r.settingsTab = reviewRecordingTab
		r.settingsOpen = true
	}
	trigger.Expanded(r.settingsOpen)
}

func (a *app) reviewSettingsDialog(c *ui.Context) {
	r := &a.review
	_, height := c.Size()
	sunbeam.Dialog(c, &r.settingsOpen, locales.Settings(), func() {
		tabs := []string{locales.SettingsGeneral(), locales.RecordingSettings(), locales.SettingsAdvanced()}
		sunbeam.Tabs(c, &r.settingsTab, tabs...).AlignSelf(ui.Start)
		reviewSettingsPage(c.Key(r.settingsTab), tabs[r.settingsTab], func() { a.reviewSettingsContent(c) })
		if r.settingsTab == reviewRecordingTab {
			a.recordingSettingsActions(c)
			return
		}
		ui.Row(c).Shrink(0).Justify(ui.End).Children(func() {
			if sunbeam.Button(c, locales.Close()).Clicked() {
				r.settingsOpen = false
			}
		})
	}).Height(min(reviewSettingsHeight, height-2*reviewInset))
}

func (a *app) reviewSettingsContent(c *ui.Context) {
	switch a.review.settingsTab {
	case reviewGeneralTab:
		label := locales.SettingsLanguage()
		english := locales.SettingsEnglish()
		ui.Field(c, label, func() {
			sunbeam.Select(c, &sunbeam.SelectState{}, &english, []string{english}).
				AlignSelf(ui.Start).Label(label).Disabled(true)
		})
	case reviewRecordingTab:
		a.recordingSettingsFields(c)
	case reviewAdvancedTab:
		label := locales.SettingsPUBGAPIKey()
		var key string
		ui.Field(c, label, func() {
			sunbeam.TextInput(c, &key, "").FillWidth().Label(label).Password().Disabled(true)
		})
	}
}

func reviewSettingsPage(c *ui.Context, title string, build func()) {
	ui.Scroll(c).FillWidth().Grow(1).MinHeight(0).Gap(reviewGap).Role(ui.RoleTabPanel).Label(title).Children(build)
}
