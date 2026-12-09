//go:build windows

package desktop

import (
	"math"
	"slices"
	"strconv"
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

// Keep the full focus outline inside controls at the edge of the scroll viewport.
const recordingFieldFocusOffset = -2 * sunbeam.SpaceHairline

// Match the default menu width of the pinned Sunbeam Select for these short options.
const recordingSelectWidth = 176

type recordingSettingsForm struct {
	size, fps recordingSettingChoice
	bitrate   float64
	color     autorecord.RecordingColor
	message   string
}

type recordingSettingChoice struct {
	value   string
	options []string
	menu    sunbeam.SelectState
}

func formFromSettings(settings autorecord.CaptureSettings) recordingSettingsForm {
	var form recordingSettingsForm
	form.setValues(settings)
	form.size.setOptions([]string{"1280 × 720", "1920 × 1080", "2560 × 1440", "3840 × 2160"})
	form.fps.setOptions([]string{"24", "30", "60", "90", "120", "144", "165", "240"})
	return form
}

func (f *recordingSettingsForm) setValues(settings autorecord.CaptureSettings) {
	f.size.value = strings.Replace(settings.Size, "x", " × ", 1)
	f.fps.value = strconv.FormatUint(uint64(settings.FPS), 10)
	f.bitrate = float64(settings.BitrateMbps)
	f.color = settings.Color
	f.message = ""
}

func (choice *recordingSettingChoice) setOptions(options []string) {
	choice.options = options
	if !slices.Contains(options, choice.value) {
		choice.options = append(options, choice.value)
	}
}

func (a *app) recordingSettingsFields(c *ui.Context) {
	f := &a.captureForm
	recordingSettingSelect(c, locales.RecordingResolution(), &f.size)
	recordingSettingSelect(c, locales.RecordingFrameRate(), &f.fps)
	recordingBitrateSlider(c, &f.bitrate)
	recordingColorControls(c, f)
	if f.message != "" {
		reviewMuted(c, f.message).Role(ui.RoleAlert).TextColor(sunbeam.Colors(c).Danger)
	}
}

func (a *app) recordingSettingsActions(c *ui.Context) {
	ui.Row(c).Wrap().Gap(reviewGap).AlignItems(ui.Center).Children(func() {
		if sunbeam.Button(c, locales.RecordingDefaults()).Clicked() {
			a.captureForm.setValues(autorecord.DefaultCaptureSettings())
		}
		ui.Spacer(c).Grow(1)
		if sunbeam.Button(c, locales.Cancel()).Clicked() {
			a.review.settingsOpen = false
		}
		if sunbeam.PrimaryButton(c, locales.Save()).Clicked() {
			a.saveRecordingSettings()
		}
	})
}

func recordingSettingSelect(c *ui.Context, label string, choice *recordingSettingChoice) {
	ui.Field(c, label, func() {
		sunbeam.Select(c, &choice.menu, &choice.value, choice.options).
			Width(recordingSelectWidth).AlignSelf(ui.Start).Label(label).
			FocusRingOffset(recordingFieldFocusOffset)
	})
}

func recordingBitrateSlider(c *ui.Context, value *float64) {
	label := locales.RecordingBitrate()
	ui.Field(c, label, func() {
		ui.Row(c).FillWidth().AlignItems(ui.Center).Gap(reviewGap).Children(func() {
			sunbeam.Slider(c, value, 1, autorecord.MaxBitrateMbps).
				Step(1).Grow(1).Label(label).FocusRingOffset(recordingFieldFocusOffset)
			reading := locales.RecordingBitrateValue(int(math.Round(*value)))
			reviewMuted(c, reading).Width(20 * sunbeam.SpaceUnit).TextAlign(ui.End).AccessHidden(true)
		})
	})
}

func recordingColorControls(c *ui.Context, f *recordingSettingsForm) {
	colors := []autorecord.RecordingColor{autorecord.ColorSDR, autorecord.ColorHDR, autorecord.ColorAuto}
	index := max(0, slices.Index(colors, f.color))
	ui.Field(c, locales.RecordingColor(), func() {
		sunbeam.Segmented(c, &index, locales.RecordingSDR(), locales.RecordingHDR(), locales.RecordingAuto()).
			AlignSelf(ui.Start)
	})
	f.color = colors[index]
}

func (a *app) saveRecordingSettings() {
	settings, err := a.captureForm.settings()
	if err == nil {
		err = a.saveCaptureSettings(settings)
	}
	if err != nil {
		a.captureForm.message = err.Error()
		return
	}
	a.review.settingsOpen = false
	a.window.Invalidate()
}

func (f recordingSettingsForm) settings() (autorecord.CaptureSettings, error) {
	fps, err := strconv.ParseUint(f.fps.value, 10, 32)
	if err != nil {
		return autorecord.CaptureSettings{}, err
	}
	return autorecord.CaptureSettings{
		Size:        strings.Replace(f.size.value, " × ", "x", 1),
		FPS:         uint32(fps),
		BitrateMbps: uint32(math.Round(f.bitrate)),
		Color:       f.color,
	}, nil
}
