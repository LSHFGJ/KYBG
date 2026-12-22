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
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

// Keep the full focus outline inside controls at the edge of the scroll viewport.
const recordingFieldFocusOffset = -2 * sunbeam.SpaceHairline

// Match the default menu width of the pinned Sunbeam Select for these short options.
const recordingSelectWidth = 176

var recordingColors = []autorecord.RecordingColor{
	autorecord.ColorSDR,
	autorecord.ColorHDR,
	autorecord.ColorAuto,
}

type recordingSettingsForm struct {
	size, fps recordingSettingChoice
	bitrate   *ui.Signal[float64]
	colorIdx  *ui.Signal[int]
	message   *ui.Signal[string]
}

type recordingSettingChoice struct {
	value   *ui.Signal[string]
	options []string
	menu    *ui.Signal[bool]
}

func (choice *recordingSettingChoice) ensure() {
	if choice.value == nil {
		choice.value = ui.NewSignal("")
	}
	if choice.menu == nil {
		choice.menu = ui.NewSignal(false)
	}
}

func (f *recordingSettingsForm) ensure() {
	f.size.ensure()
	f.fps.ensure()
	if f.bitrate == nil {
		f.bitrate = ui.NewSignal(float64(0))
	}
	if f.colorIdx == nil {
		f.colorIdx = ui.NewSignal(0)
	}
	if f.message == nil {
		f.message = ui.NewSignal("")
	}
}

func formFromSettings(settings autorecord.CaptureSettings) recordingSettingsForm {
	var form recordingSettingsForm
	form.ensure()
	form.setValues(settings)
	form.size.setOptions([]string{"1280 × 720", "1920 × 1080", "2560 × 1440", "3840 × 2160"})
	form.fps.setOptions([]string{"24", "30", "60", "90", "120", "144", "165", "240"})
	return form
}

func (f *recordingSettingsForm) setValues(settings autorecord.CaptureSettings) {
	f.ensure()
	f.size.value.Set(strings.Replace(settings.Size, "x", " × ", 1))
	f.fps.value.Set(strconv.FormatUint(uint64(settings.FPS), 10))
	f.bitrate.Set(float64(settings.BitrateMbps))
	f.colorIdx.Set(max(0, slices.Index(recordingColors, settings.Color)))
	f.message.Set("")
}

func (choice *recordingSettingChoice) setOptions(options []string) {
	choice.ensure()
	choice.options = options
	current := choice.value.Peek()
	if !slices.Contains(options, current) {
		choice.options = append(options, current)
	}
}

func (a *app) recordingSettingsFields() {
	f := &a.captureForm
	f.ensure()
	recordingSettingSelect(locales.RecordingResolution(), &f.size)
	recordingSettingSelect(locales.RecordingFrameRate(), &f.fps)
	recordingBitrateSlider(f.bitrate)
	recordingColorControls(f.colorIdx)
	ui.Dynamic(func() {
		if msg := f.message.Get(); msg != "" {
			reviewMuted(msg).Role(ui.RoleAlert).Style(
				s.TextColor(func() s.Color { return sunbeam.Colors().Danger }),
			)
		}
	})
}

func (a *app) recordingSettingsActions() {
	ui.Row().Style(s.Wrap(true), s.Gap(reviewGap), s.Align(s.Center)).Children(func() {
		sunbeam.Button(locales.RecordingDefaults()).OnClick(func() {
			a.captureForm.setValues(autorecord.DefaultCaptureSettings())
		})
		ui.Spacer().Style(s.Grow(1))
		sunbeam.Button(locales.Cancel()).OnClick(func() {
			a.review.settingsOpen = false
			a.notifyReview()
		})
		sunbeam.PrimaryButton(locales.Save()).OnClick(a.saveRecordingSettings)
	})
}

func recordingSettingSelect(label string, choice *recordingSettingChoice) {
	ui.Field(label, func() {
		sunbeam.Select(choice.value, choice.options, choice.menu).
			Style(s.Width(recordingSelectWidth), s.AlignSelf(s.Start)).
			Label(label).FocusRingOffset(recordingFieldFocusOffset)
	})
}

func recordingBitrateSlider(value *ui.Signal[float64]) {
	label := locales.RecordingBitrate()
	st := sunbeam.TypeBodySM
	ui.Field(label, func() {
		ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Gap(reviewGap)).Children(func() {
			sunbeam.Slider(value, 1, autorecord.MaxBitrateMbps).
				Style(s.Grow(1)).Step(1).Label(label).FocusRingOffset(recordingFieldFocusOffset)
			ui.Text(func() string {
				return locales.RecordingBitrateValue(int(math.Round(value.Get())))
			}).Style(
				s.FontSize(st.Size),
				s.FontWeight(st.Weight),
				s.LineHeight(st.LineHeight),
				s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }),
				s.Width(20*sunbeam.SpaceUnit),
				s.TextAlign(s.End),
			).AccessHidden(true)
		})
	})
}

func recordingColorControls(colorIdx *ui.Signal[int]) {
	ui.Field(locales.RecordingColor(), func() {
		sunbeam.Segmented(colorIdx, locales.RecordingSDR(), locales.RecordingHDR(), locales.RecordingAuto()).
			Style(s.AlignSelf(s.Start))
	})
}

func (a *app) saveRecordingSettings() {
	settings, err := a.captureForm.settings()
	if err == nil {
		err = a.saveCaptureSettings(settings)
	}
	if err != nil {
		a.captureForm.ensure()
		a.captureForm.message.Set(err.Error())
		return
	}
	a.review.settingsOpen = false
	a.notifyReview()
	a.notifyStatus()
}

func (f recordingSettingsForm) settings() (autorecord.CaptureSettings, error) {
	f.ensure()
	fps, err := strconv.ParseUint(f.fps.value.Peek(), 10, 32)
	if err != nil {
		return autorecord.CaptureSettings{}, err
	}
	idx := f.colorIdx.Peek()
	if idx < 0 || idx >= len(recordingColors) {
		idx = 0
	}
	return autorecord.CaptureSettings{
		Size:        strings.Replace(f.size.value.Peek(), " × ", "x", 1),
		FPS:         uint32(fps),
		BitrateMbps: uint32(math.Round(f.bitrate.Peek())),
		Color:       recordingColors[idx],
	}, nil
}
