//go:build windows

package desktop

import (
	"context"
	"errors"
	"sync/atomic"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo"
	"github.com/egoist/mygo/ui"
)

type app struct {
	pipe               string
	window             *mygo.Window
	busy               bool
	closed             bool
	heading            string
	detail             string
	auto               autorecord.Status
	latest             string
	dir                string
	replayDir          string
	captureSettings    atomic.Pointer[autorecord.CaptureSettings]
	captureOptionsOpen bool
	captureForm        recordingSettingsForm
	maxBytes           uint64
	reserveBytes       uint64
	cancel             context.CancelFunc
	ctx                context.Context
	done               chan struct{}
	pinBusy            bool
	pinMessage         string
	review             reviewState
	starredRecordings  map[string]bool
	reviewFont         string
	player             reviewPlayer
}

type Options struct {
	Pipe            string
	RecordingDir    string
	ReplayDir       string
	CaptureSettings autorecord.CaptureSettings
	MaxBytes        uint64
	ReserveBytes    uint64
}

func Run(options Options) error {
	settings := options.CaptureSettings
	if settings == (autorecord.CaptureSettings{}) {
		settings = autorecord.DefaultCaptureSettings()
	}
	if err := settings.Validate(); err != nil {
		return err
	}
	ctx, cancel := context.WithCancel(context.Background())
	a := &app{pipe: options.Pipe, dir: options.RecordingDir, replayDir: options.ReplayDir, maxBytes: options.MaxBytes,
		reserveBytes: options.ReserveBytes, ctx: ctx, cancel: cancel, done: make(chan struct{})}
	a.captureSettings.Store(&settings)
	a.reviewFont = loadReviewFont()
	mygo.Theme.SetSource(mygo.ThemeDark)
	mygo.App.WhenReady(a.open)
	err := mygo.App.Run()
	cancel()
	a.player.stop()
	if a.window != nil {
		<-a.done
	}
	return err
}

func (a *app) currentCaptureSettings() autorecord.CaptureSettings {
	if settings := a.captureSettings.Load(); settings != nil {
		return *settings
	}
	return autorecord.DefaultCaptureSettings()
}

func (a *app) saveCaptureSettings(settings autorecord.CaptureSettings) error {
	if err := settings.Validate(); err != nil {
		return err
	}
	a.captureSettings.Store(&settings)
	return nil
}

func (a *app) open() {
	a.window = mygo.NewWindow(mygo.WindowOptions{
		Title: locales.AppTitle(), Width: 1240, Height: 680,
		MinWidth: 1080, MinHeight: 540, UseContentSize: true,
		TitleBarStyle: mygo.TitleBarHidden, TitleBarHeight: int(reviewTitleBarHeight),
		Content: ui.View(a.view),
	})
	a.window.OnClosed(func() {
		a.closed = true
		a.closeReview()
		a.cancel()
	})
	a.auto = autorecord.Status{State: "waiting", Detail: "Preparing automatic recording..."}
	go a.runAutomatic(a.ctx)
	a.connect()
	a.window.Invalidate()
}

func (a *app) view(c *ui.Context) {
	c.SetTheme(sunbeam.Theme(true))
	if a.review.open {
		if a.reviewFont != "" {
			theme := sunbeam.Theme(true)
			theme.Font = a.reviewFont
			c.SetTheme(theme)
		}
		a.reviewView(c)
		return
	}
	ui.Column(c).Fill().Children(func() {
		bar := c.TitleBar()
		ui.Box(c).FillWidth().Height(max(bar.Height, reviewTitleBarHeight)).
			MarginRight(bar.Right).Shrink(0).DragWindow()
		if a.captureOptionsOpen {
			a.recordingSettingsView(c)
		} else {
			a.recorderView(c)
		}
	})
}

func (a *app) recorderView(c *ui.Context) {
	ui.Column(c).Fill().Padding(40).Gap(20).Children(func() {
		ui.Text(c, "Recorder").FontSize(30).Bold()
		ui.Text(c, a.heading).FontSize(22).Bold()
		ui.Text(c, a.detail).FontSize(14)
		label := "Retry"
		if a.heading == "Recorder connected" {
			label = "Refresh"
		}
		if a.busy {
			label = "Connecting..."
		}
		if ui.PrimaryButton(c, label).Clicked() && !a.busy {
			a.connect()
		}
		ui.Text(c, "Automatic recording").FontSize(22).Bold()
		ui.Text(c, automaticMessage(a.auto)).FontSize(14)
		if ui.Button(c, "Recording Settings").Clicked() {
			a.openRecordingSettings()
		}
		if a.dir != "" && ui.PrimaryButton(c, "Open Recordings").Clicked() {
			path := a.dir
			go openPath(path)
		}
		if ui.PrimaryButton(c, "Review Recordings").Clicked() {
			a.openReview()
		}
		a.latestControls(c)
	})
}

func (a *app) latestControls(c *ui.Context) {
	if a.latest == "" {
		return
	}
	if ui.PrimaryButton(c, "Open Latest Recording").Clicked() {
		path := a.latest
		go openPath(path)
	}
	if ui.PrimaryButton(c, "Pin Latest Recording").Clicked() && !a.pinBusy {
		a.setLatestPinned(true)
	}
	if ui.PrimaryButton(c, "Unpin Latest Recording").Clicked() && !a.pinBusy {
		a.setLatestPinned(false)
	}
	if a.pinMessage != "" {
		ui.Text(c, a.pinMessage).FontSize(14)
	}
}

func (a *app) connect() {
	a.busy = true
	a.heading = "Connecting"
	a.detail = "Checking the recorder..."
	go func() {
		result, err := connectRecorder(a.pipe)
		mygo.RunOnMain(func() {
			if a.closed {
				return
			}
			a.busy = false
			if err != nil {
				a.heading = "Recorder unavailable"
				a.detail = connectionMessage(err)
			} else {
				a.heading = "Recorder connected"
				a.detail = "Status available"
				if result.State == "idle" {
					a.detail = "Idle"
				}
			}
			a.window.Invalidate()
		})
	}()
}

func connectionMessage(err error) string {
	switch {
	case errors.Is(err, errInvalidPipe):
		return "Invalid pipe name. Check the --pipe-name option and restart."
	case errors.Is(err, errRecorderMissing):
		return "Recorder not found. Restore the recorder beside the app, then retry."
	case errors.Is(err, errRecorderStart):
		return "Recorder could not start. Check its permissions, then retry."
	case errors.Is(err, errIncompatible):
		return "The recorder is incompatible. Update it, then retry."
	default:
		return "Check that the recorder is available, then try again."
	}
}
