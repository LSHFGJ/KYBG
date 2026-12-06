//go:build windows

package desktop

import (
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo"
)

func (a *app) setLatestPinned(pinned bool) {
	path := a.latest
	options := recordinglibrary.Options{Root: a.dir, MaxBytes: a.maxBytes, ReserveBytes: a.reserveBytes}
	a.pinBusy = true
	a.pinMessage = "Updating recording..."
	go func() {
		err := setPinned(options, path, pinned)
		mygo.RunOnMain(func() {
			if a.closed {
				return
			}
			a.pinBusy = false
			if a.latest != path {
				return
			}
			a.pinMessage = "Recording unpinned."
			if pinned {
				a.pinMessage = "Recording pinned; it will not be removed by the storage quota."
			}
			if err != nil {
				a.pinMessage = "Could not update this recording. It may have been removed."
			}
			a.window.Invalidate()
		})
	}()
}

func setPinned(options recordinglibrary.Options, path string, pinned bool) error {
	lib, err := recordinglibrary.Open(options)
	if err != nil {
		return err
	}
	defer func() { _ = lib.Close() }()
	if pinned {
		_, err = lib.Pin(path)
	} else {
		_, err = lib.Unpin(path)
	}
	return err
}
