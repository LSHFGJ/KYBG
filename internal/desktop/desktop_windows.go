//go:build windows

package desktop

import (
	"context"
	"errors"
	"sync/atomic"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/recorderclient"
	"github.com/egoist/mygo"
	"github.com/egoist/mygo/native"
	"github.com/egoist/mygo/ui"
)

type app struct {
	pipe              string
	window            *mygo.Window
	closed            bool
	heading           string
	detail            string
	auto              autorecord.Status
	dir               string
	replayDir         string
	captureSettings   atomic.Pointer[autorecord.CaptureSettings]
	captureForm       recordingSettingsForm
	maxBytes          uint64
	reserveBytes      uint64
	cancel            context.CancelFunc
	ctx               context.Context
	done              chan struct{}
	review            reviewState
	reviewAccounts    reviewAccounts
	starredRecordings map[string]bool
	reviewFont        string
	player            reviewPlayer
	map3dCfg          map3dConfig
	map3dTexture      *native.Texture
	map3dPackDraft    string
	map3dPackBrowsing bool
	map3dPackStatus   string
	calibrationOnly   bool
	calLab            *calibrationLab
	sig               appSignals
}

type Options struct {
	Pipe            string
	RecordingDir    string
	ReplayDir       string
	CaptureSettings autorecord.CaptureSettings
	MaxBytes        uint64
	ReserveBytes    uint64
	CalibrationOnly bool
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
		reserveBytes: options.ReserveBytes, calibrationOnly: options.CalibrationOnly, ctx: ctx, cancel: cancel,
		done: make(chan struct{}), map3dTexture: native.NewTexture()}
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
	if a.calibrationOnly {
		a.openCalibrationLab()
		return
	}
	a.heading = locales.RecorderConnecting()
	a.detail = locales.RecorderChecking()
	a.auto = autorecord.Status{State: "waiting", Detail: "Preparing automatic recording..."}
	if cfg, err := loadMap3DConfig(); err == nil {
		a.map3dCfg = cfg
	}
	a.prepareReview()
	a.review.map3d.texture = a.ensureMap3DTexture()
	a.ensureSignals()
	a.syncBoundSignals()
	a.window = mygo.NewWindow(mygo.WindowOptions{
		Title: locales.AppTitle(), Width: 1240, Height: 680,
		MinWidth: 1080, MinHeight: 540, UseContentSize: true,
		TitleBarStyle: mygo.TitleBarHidden, TitleBarHeight: int(reviewTitleBarHeight),
		Content: ui.View(a.view),
	})
	a.window.OnClosed(func() {
		a.closed = true
		if a.calLab != nil && a.calLab.win != nil && !a.calLab.win.IsDestroyed() {
			a.calLab.win.Close()
		}
		a.closeReview()
		a.cancel()
	})
	a.startReviewCatalog()
	go a.runAutomatic(a.ctx)
	go a.runRecorderStatus(a.ctx)
}

func (a *app) ensureMap3DTexture() *native.Texture {
	if a.map3dTexture == nil {
		a.map3dTexture = native.NewTexture()
	}
	if a.review.map3d.texture == nil {
		a.review.map3d.texture = a.map3dTexture
	}
	return a.map3dTexture
}

func (a *app) view() {
	c := ui.Current()
	theme := sunbeam.Theme(true)
	if a.reviewFont != "" {
		theme.Font = a.reviewFont
	}
	c.SetTheme(theme)
	a.installSignalMirrors()
	a.reviewView()
}

func (a *app) runRecorderStatus(ctx context.Context) {
	var nextStart time.Time
	for ctx.Err() == nil {
		allowStart := !time.Now().Before(nextStart)
		result, err := connectRecorder(ctx, a.pipe, allowStart)
		if allowStart && err != nil && !errors.Is(err, errRecorderMissing) {
			nextStart = time.Now().Add(recorderRestartDelay)
		}
		if err == nil {
			nextStart = time.Time{}
		}
		if allowStart || !isTransient(err) {
			heading, detail := recorderStatusText(result, err)
			a.applyRecorderStatus(ctx, heading, detail)
		}
		if errors.Is(err, errInvalidPipe) || !sleepContext(ctx, recorderRefreshDelay) {
			return
		}
	}
}

func (a *app) applyRecorderStatus(ctx context.Context, heading, detail string) {
	a.postUI(func() {
		if ctx.Err() != nil {
			return
		}
		if a.heading == heading && a.detail == detail {
			return
		}
		a.heading = heading
		a.detail = detail
		a.notifyStatus()
	})
}

func recorderStatusText(result recorderclient.StatusResult, err error) (string, string) {
	if err != nil {
		return locales.RecorderUnavailable(), connectionMessage(err)
	}
	detail := locales.RecorderStatusAvailable()
	if result.State == "idle" {
		detail = locales.RecorderIdle()
	}
	return locales.RecorderConnected(), detail
}

func connectionMessage(err error) string {
	switch {
	case errors.Is(err, errInvalidPipe):
		return "Invalid pipe name. Check the --pipe-name option and restart."
	case errors.Is(err, errRecorderMissing):
		return "Recorder not found. Restore the recorder beside the app."
	case errors.Is(err, errRecorderStart):
		return "Recorder could not start. Check its permissions."
	case errors.Is(err, errIncompatible):
		return "The recorder is incompatible. Update it to match this app."
	default:
		return "Waiting for the recorder to become available."
	}
}
