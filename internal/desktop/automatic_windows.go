//go:build windows

package desktop

import (
	"context"
	"errors"
	"os"
	"path/filepath"

	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo"
	"golang.org/x/sys/windows"
)

func (a *app) runAutomatic(ctx context.Context) {
	defer close(a.done)
	config, err := a.automaticConfig()
	if err != nil {
		a.notify(autorecord.Status{State: "error", Detail: "Could not locate the recording folders or recorder."})
		return
	}
	mygo.RunOnMain(func() {
		if !a.closed {
			a.dir = config.RecordingDir
			a.window.Invalidate()
		}
	})
	a.loadRecent(config)
	mutex, err := acquireAutomaticMutex()
	if err != nil {
		a.notify(autorecord.Status{State: "error", Detail: err.Error()})
		return
	}
	defer func() { _ = windows.CloseHandle(mutex) }()
	if ctx.Err() == nil {
		if err := autorecord.Run(ctx, config, a.notify); err != nil && ctx.Err() == nil {
			mygo.RunOnMain(func() {
				if !a.closed && a.auto.State != "error" {
					a.auto = autorecord.Status{State: "error", Detail: "Automatic recording stopped unexpectedly."}
					a.window.Invalidate()
				}
			})
		}
	}
}

func (a *app) automaticConfig() (autorecord.Config, error) {
	var config autorecord.Config
	dir := a.dir
	if dir == "" {
		videos, err := windows.KnownFolderPath(windows.FOLDERID_Videos, 0)
		if err != nil {
			return config, err
		}
		dir = filepath.Join(videos, "KYBG")
	}
	demos := a.replayDir
	if demos == "" {
		local, err := windows.KnownFolderPath(windows.FOLDERID_LocalAppData, 0)
		if err != nil {
			return config, err
		}
		demos = filepath.Join(local, "TslGame", "Saved", "Demos")
	} else if !filepath.IsAbs(demos) {
		return config, errors.New("replay directory must be an absolute path")
	}
	exe, err := os.Executable()
	if err != nil {
		return config, err
	}
	return autorecord.Config{
		RecorderPath: filepath.Join(filepath.Dir(exe), "kybg-recorder.exe"),
		RecordingDir: dir, DemosDir: demos,
		MaxBytes: a.maxBytes, ReserveBytes: a.reserveBytes, CaptureSettings: a.currentCaptureSettings,
	}, nil
}

func (a *app) loadRecent(config autorecord.Config) {
	lib, err := recordinglibrary.Open(recordinglibrary.Options{
		Root: config.RecordingDir, MaxBytes: config.MaxBytes, ReserveBytes: config.ReserveBytes,
	})
	if err != nil {
		return
	}
	defer func() { _ = lib.Close() }()
	paths, err := lib.Recent()
	if err != nil || len(paths) == 0 {
		return
	}
	mygo.RunOnMain(func() {
		if !a.closed && a.latest == "" {
			a.latest = paths[0]
			a.window.Invalidate()
		}
	})
}

func (a *app) notify(status autorecord.Status) {
	mygo.RunOnMain(func() {
		if a.closed {
			return
		}
		a.auto = status
		if status.Latest != "" {
			if status.Latest != a.latest {
				a.pinMessage = ""
			}
			a.latest = status.Latest
		}
		a.window.Invalidate()
	})
}

func automaticMessage(status autorecord.Status) string {
	label := "Waiting for a match"
	switch status.State {
	case "recording":
		label = "Recording match"
	case "saved":
		label = "Recording saved"
	case "error":
		label = "Automatic recording unavailable"
	}
	if status.Detail != "" {
		label += ": " + status.Detail
	}
	return label
}

func acquireAutomaticMutex() (windows.Handle, error) {
	user, err := windows.GetCurrentProcessToken().GetTokenUser()
	if err != nil {
		return 0, errors.New("could not identify the current user")
	}
	name, err := windows.UTF16PtrFromString(`Local\KYBG-AutomaticRecording-` + user.User.Sid.String())
	if err != nil {
		return 0, errors.New("could not create the automatic recording lock")
	}
	handle, err := windows.CreateMutex(nil, false, name)
	if errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		_ = windows.CloseHandle(handle)
		return 0, errors.New("automatic recording is already running in another window")
	}
	if err != nil {
		return 0, errors.New("could not create the automatic recording lock")
	}
	return handle, nil
}

func openPath(path string) {
	target, err := windows.UTF16PtrFromString(path)
	if err == nil {
		_ = windows.ShellExecute(0, nil, target, nil, nil, windows.SW_SHOWNORMAL)
	}
}
