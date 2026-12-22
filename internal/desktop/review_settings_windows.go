//go:build windows

package desktop

import (
	"path/filepath"
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

const (
	reviewGeneralTab = iota
	reviewRecordingTab
	reviewAdvancedTab
)

const (
	reviewSettingsHeight       = 140 * sunbeam.SpaceUnit
	reviewSettingsChromeHeight = 47 * sunbeam.SpaceUnit
)

func (a *app) reviewSettingsButton() {
	r := &a.review
	trigger := sunbeam.IconButton(reviewSettingsIcon, locales.Settings())
	reviewFooterIconStyle(trigger)
	trigger.Expanded(a.sig.settingsOpen).OnClick(func() {
		a.captureForm = formFromSettings(a.currentCaptureSettings())
		a.map3dPackDraft = a.map3dCfg.PackDir
		a.map3dPackStatus = formatMap3DPackStatus(probeMap3DPack(a.map3dCfg.PackDir), "")
		r.settingsTab = reviewRecordingTab
		r.settingsOpen = true
		a.notifyReview()
	})
}

func (a *app) reviewSettingsDialog() {
	c := ui.Current()
	r := &a.review
	sunbeam.Dialog(a.sig.settingsOpen, locales.Settings(), func() {
		tabs := []string{locales.SettingsGeneral(), locales.RecordingSettings(), locales.SettingsAdvanced()}
		sunbeam.Tabs(a.sig.settingsTab, tabs...).Style(s.AlignSelf(s.Start))
		ui.ScrollView().Style(
			s.Width(s.Fill),
			s.Height(func() s.Length {
				return s.Px(max(0, min(reviewSettingsHeight, c.Size().Get().Height-2*reviewInset)-reviewSettingsChromeHeight))
			}),
			s.MinHeight(0),
			s.Gap(reviewGap),
		).Role(ui.RoleTabPanel).Label(func() string {
			tab := a.sig.settingsTab.Get()
			if tab >= 0 && tab < len(tabs) {
				return tabs[tab]
			}
			return locales.Settings()
		}).Children(func() {
			ui.Dynamic(func() {
				a.reviewSettingsContent(a.sig.settingsTab.Get())
			})
		})
		ui.Show(func() bool {
			return a.sig.settingsTab.Get() == reviewRecordingTab
		}, a.recordingSettingsActions, func() {
			ui.Row().Style(s.NoShrink(true), s.Justify(s.End)).Children(func() {
				sunbeam.Button(locales.Close()).OnClick(func() {
					r.settingsOpen = false
					a.notifyReview()
				})
			})
		})
	})
}

func (a *app) reviewSettingsContent(tab int) {
	switch tab {
	case reviewGeneralTab:
		label := locales.SettingsLanguage()
		english := ui.NewSignal(locales.SettingsEnglish())
		ui.Field(label, func() {
			sunbeam.Select(english, []string{english.Peek()}).
				Style(s.AlignSelf(s.Start)).Label(label).Disabled(true)
		})
		a.map3dPackDirectorySettings()
	case reviewRecordingTab:
		a.recordingSettingsFields()
	case reviewAdvancedTab:
		label := locales.SettingsPUBGAPIKey()
		key := ui.NewSignal("")
		ui.Field(label, func() {
			sunbeam.TextInput(key, "").Password(true).Style(s.Width(s.Fill)).Label(label).Disabled(true)
		})
	}
}

func (a *app) map3dPackDirectorySettings() {
	draft := ui.NewSignal(a.map3dPackDraft)
	ui.Watch(func() string {
		_ = a.sig.review.Get()
		return a.map3dPackDraft
	}, func(val, _ string) {
		syncStringSignal(draft, val)
	})
	ui.Field(map3dPackDirLabel, func() {
		ui.Column().Style(s.Width(s.Fill), s.Gap(sunbeam.SpaceUnit)).Children(func() {
			sunbeam.TextInput(draft, map3dPackDirPlaceholder).OnChange(func() {
				a.map3dPackDraft = draft.Peek()
			}).Style(s.Width(s.Fill)).Label(map3dPackDirLabel)
			ui.Row().Style(s.Gap(reviewGap), s.Align(s.Center)).Children(func() {
				sunbeam.Button(map3dBrowseButtonLabel).Disabled(func() bool {
					_ = a.sig.review.Get()
					return a.map3dPackBrowsing
				}).OnClick(a.browseMap3DPackDir)
				sunbeam.PrimaryButton(map3dSaveButtonLabel).OnClick(a.saveMap3DPackDir)
			})
			ui.Dynamic(func() {
				_ = a.sig.review.Get()
				if status := a.map3dPackStatus; status != "" {
					reviewMuted(status)
				}
			})
		})
	})
}

func (a *app) browseMap3DPackDir() {
	if a.map3dPackBrowsing {
		return
	}
	a.map3dPackBrowsing = true
	a.notifyReview()
	defaultPath := resolveMap3DPackDir(a.map3dPackDraft, defaultMap3DPackEnv())
	ctx := a.ctx
	go func() {
		paths, err := mygo.Dialog.Open(mygo.OpenDialogOptions{
			Parent:      a.window,
			Title:       map3dBrowseDialogTitle,
			DefaultPath: defaultPath,
			Directory:   true,
		})
		a.postUI(func() {
			a.map3dPackBrowsing = false
			if ctx.Err() != nil || err != nil || len(paths) == 0 {
				a.notifyReview()
				return
			}
			a.map3dPackDraft = filepath.Clean(paths[0])
			a.map3dPackStatus = formatMap3DPackStatus(probeMap3DPack(a.map3dPackDraft), "")
			a.notifyReview()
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
		a.notifyReview()
		return
	}
	a.review.map3d.invalidatePackProbe()
	probe := probeMap3DPack(a.map3dCfg.PackDir)
	a.map3dPackStatus = formatMap3DPackStatus(probe, map3dPackSavedPrefix)
	a.review.map3d.closeWorld()
	a.review.map3d.worldErr = ""
	if a.review.map3d.mode != map3dModeVideo {
		a.ensureMap3DWorld()
	}
	a.notifyReview()
	a.notifyMap3D()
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
