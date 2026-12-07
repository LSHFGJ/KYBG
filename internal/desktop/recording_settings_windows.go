//go:build windows

package desktop

import (
	"errors"
	"strconv"
	"strings"

	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/egoist/mygo/ui"
)

type recordingSettingsForm struct {
	size, fps, bitrate string
	color              autorecord.RecordingColor
	message            string
}

func (a *app) openRecordingSettings() {
	a.captureForm = formFromSettings(a.currentCaptureSettings())
	a.captureOptionsOpen = true
	a.window.Invalidate()
}

func formFromSettings(settings autorecord.CaptureSettings) recordingSettingsForm {
	return recordingSettingsForm{
		size: settings.Size, fps: strconv.FormatUint(uint64(settings.FPS), 10),
		bitrate: strconv.FormatUint(uint64(settings.BitrateMbps), 10), color: settings.Color,
	}
}

func (a *app) recordingSettingsView(c *ui.Context) {
	f := &a.captureForm
	defaults := formFromSettings(autorecord.DefaultCaptureSettings())
	ui.Scroll(c).Fill().Padding(24).Gap(12).Children(func() {
		ui.Text(c, "Recording Settings").FontSize(26).Bold()
		ui.Text(c, "Changes apply to the next clip and last for this app run.")
		if ui.Button(c, "Back to Recorder").Clicked() {
			a.captureOptionsOpen = false
			return
		}
		if ui.Button(c, "Use Economical Defaults").Clicked() {
			*f = defaults
		}
		ui.Text(c, "Resolution (width x height)").Bold()
		ui.TextInput(c.Key("capture-size"), &f.size).Placeholder(defaults.size)
		ui.Text(c, "Frames per second (1–240)").Bold()
		ui.TextInput(c.Key("capture-fps"), &f.fps).Placeholder(defaults.fps)
		ui.Text(c, "Video bitrate in Mbps (1–60)").Bold()
		ui.TextInput(c.Key("capture-bitrate"), &f.bitrate).Placeholder(defaults.bitrate)
		recordingColorControls(c, f)
		if f.message != "" {
			ui.Text(c, "Error: "+f.message)
		}
		if ui.PrimaryButton(c, "Save Settings").Clicked() {
			a.saveRecordingSettings()
		}
	})
}

func recordingColorControls(c *ui.Context, f *recordingSettingsForm) {
	ui.Text(c, "Color: "+strings.ToUpper(string(f.color))).Bold()
	ui.Row(c.Key("capture-color")).Gap(8).Children(func() {
		if ui.Button(c.Key("capture-color-sdr"), "SDR").Clicked() {
			f.color = autorecord.ColorSDR
		}
		if ui.Button(c.Key("capture-color-hdr"), "HDR").Clicked() {
			f.color = autorecord.ColorHDR
		}
		if ui.Button(c.Key("capture-color-auto"), "Auto").Clicked() {
			f.color = autorecord.ColorAuto
		}
	})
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
	a.captureOptionsOpen = false
	a.window.Invalidate()
}

func (f recordingSettingsForm) settings() (autorecord.CaptureSettings, error) {
	var settings autorecord.CaptureSettings
	fps, err := captureNumber(f.fps, autorecord.MaxCaptureFPS)
	if err != nil {
		return settings, errors.New("frames per second must be a whole number from 1 to 240")
	}
	bitrate, err := captureNumber(f.bitrate, autorecord.MaxBitrateMbps)
	if err != nil {
		return settings, errors.New("video bitrate must be a whole number from 1 to 60 Mbps")
	}
	settings = autorecord.CaptureSettings{Size: f.size, FPS: fps, BitrateMbps: bitrate, Color: f.color}
	return settings, settings.Validate()
}

func captureNumber(raw string, max uint64) (uint32, error) {
	if raw == "" || strings.Trim(raw, "0123456789") != "" {
		return 0, errors.New("invalid number")
	}
	value, err := strconv.ParseUint(raw, 10, 32)
	if err != nil || value == 0 || value > max {
		return 0, errors.New("number out of range")
	}
	return uint32(value), nil
}
