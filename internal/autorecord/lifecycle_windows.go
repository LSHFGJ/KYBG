//go:build windows

package autorecord

import (
	"context"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

type windowsWorker struct {
	inner *worker
}

func (w windowsWorker) Done() <-chan error { return w.inner.Done }
func (w windowsWorker) Stop() error        { return w.inner.Stop() }
func (w windowsWorker) Kill() error        { return w.inner.Kill() }

func (w windowsWorker) frameOriginUnixNano() int64 { return w.inner.stderr.frameOriginUnixNano() }

// Run executes the Windows automatic PUBG recording lifecycle until ctx is cancelled.
func Run(ctx context.Context, config Config, notify func(Status)) error {
	nextSettings := config.CaptureSettings
	if nextSettings == nil {
		nextSettings = DefaultCaptureSettings
	}
	return runController(ctx, config, controllerDeps{
		notify:    notify,
		findState: gamewindow.FindState,
		openLibrary: func(opts recordinglibrary.Options) (libraryHandle, error) {
			return recordinglibrary.Open(opts)
		},
		newSignals: func(root string) signalPoller {
			return matchsignal.New(root)
		},
		startWorker: func(path string, target gamewindow.Target, output string) (workerHandle, error) {
			w, err := startWorker(path, workerTarget{window: target, output: output, settings: nextSettings()})
			if err != nil {
				return nil, err
			}
			return windowsWorker{inner: w}, nil
		},
	})
}
