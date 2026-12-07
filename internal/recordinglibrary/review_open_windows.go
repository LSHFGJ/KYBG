//go:build windows

package recordinglibrary

import (
	"errors"
	"io"
	"os"
	"sync"

	"golang.org/x/sys/windows"
)

type lockedRecordingHandle struct {
	mu     sync.Mutex
	handle windows.Handle
}

func openLockedRecording(path string, expected fileIdentity) (io.Closer, error) {
	ptr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return nil, err
	}
	handle, err := windows.CreateFile(
		ptr,
		windows.GENERIC_READ,
		windows.FILE_SHARE_READ,
		nil,
		windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT,
		0,
	)
	if err != nil {
		return nil, mapWindowsOpenError(err)
	}
	meta, err := readSafeHandleMeta(handle)
	if err != nil {
		_ = windows.CloseHandle(handle)
		return nil, err
	}
	if !meta.identity().matches(expected) {
		_ = windows.CloseHandle(handle)
		return nil, ErrFileChanged
	}
	return &lockedRecordingHandle{handle: handle}, nil
}

func mapWindowsOpenError(err error) error {
	if errors.Is(err, windows.ERROR_SHARING_VIOLATION) || errors.Is(err, windows.ERROR_LOCK_VIOLATION) {
		return ErrActiveStage
	}
	if errors.Is(err, os.ErrNotExist) || errors.Is(err, windows.ERROR_FILE_NOT_FOUND) || errors.Is(err, windows.ERROR_PATH_NOT_FOUND) {
		return ErrNotOwned
	}
	return err
}

func (h *lockedRecordingHandle) Close() error {
	if h == nil {
		return nil
	}
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.handle == 0 || h.handle == windows.InvalidHandle {
		return nil
	}
	err := windows.CloseHandle(h.handle)
	h.handle = windows.InvalidHandle
	return err
}
