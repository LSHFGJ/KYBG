//go:build windows

package desktop

import (
	"path/filepath"
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo"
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
		a.map3dPackDraft = a.map3dCfg.PackDir
		a.map3dPackStatus = formatMap3DPackStatus(probeMap3DPack(a.map3dCfg.PackDir), "")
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
		a.map3dPackDirectorySettings(c)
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

func (a *app) map3dPackDirectorySettings(c *ui.Context) {
	ui.Field(c, map3dPackDirLabel, func() {
		ui.Column(c).FillWidth().Gap(sunbeam.SpaceUnit).Children(func() {
			sunbeam.TextInput(c, &a.map3dPackDraft, map3dPackDirPlaceholder).
				FillWidth().Label(map3dPackDirLabel)
			ui.Row(c).Gap(reviewGap).AlignItems(ui.Center).Children(func() {
				if sunbeam.Button(c, map3dBrowseButtonLabel).Disabled(a.map3dPackBrowsing).Clicked() {
					a.browseMap3DPackDir()
				}
				if sunbeam.PrimaryButton(c, map3dSaveButtonLabel).Clicked() {
					a.saveMap3DPackDir()
				}
			})
			if status := a.map3dPackStatus; status != "" {
				reviewMuted(c, status)
			}
		})
	})
}

func (a *app) browseMap3DPackDir() {
	if a.map3dPackBrowsing {
		return
	}
	a.map3dPackBrowsing = true
	defaultPath := resolveMap3DPackDir(a.map3dPackDraft, defaultMap3DPackEnv())
	ctx := a.ctx
	go func() {
		paths, err := mygo.Dialog.Open(mygo.OpenDialogOptions{
			Parent:      a.window,
			Title:       map3dBrowseDialogTitle,
			DefaultPath: defaultPath,
			Directory:   true,
		})
		mygo.RunOnMain(func() {
			a.map3dPackBrowsing = false
			if a.closed || ctx.Err() != nil || err != nil || len(paths) == 0 {
				return
			}
			a.map3dPackDraft = filepath.Clean(paths[0])
			a.map3dPackStatus = formatMap3DPackStatus(probeMap3DPack(a.map3dPackDraft), "")
			a.window.Invalidate()
		})
	}()
}

func (a *app) saveMap3DPackDir() {
	trimmed := strings.TrimSpace(a.map3dPackDraft)
	if trimmed != "" {
		trimmed = filepath.Clean(trimmed)
	}
	a.map3dPackDraft = trimmed
	a.map3dCfg.PackDir = trimmed
	if err := saveMap3DConfig(a.map3dCfg); err != nil {
		a.map3dPackStatus = map3dPackSaveFailedPrefix + err.Error()
		a.window.Invalidate()
		return
	}
	probe := probeMap3DPack(a.map3dCfg.PackDir)
	a.map3dPackStatus = formatMap3DPackStatus(probe, map3dPackSavedPrefix)
	a.review.map3d.closeWorld()
	a.review.map3d.worldErr = ""
	if a.review.map3d.mode != map3dModeVideo {
		a.ensureMap3DWorld()
	}
	a.window.Invalidate()
}

func formatMap3DPackStatus(probe map3dPackProbe, prefix string) string {
	if probe.Valid {
		if prefix != "" {
			return prefix + probe.Dir
		}
		return map3dPackReadyPrefix + probe.Dir
	}
	return map3dPackMissingPrefix + probe.Dir
}
