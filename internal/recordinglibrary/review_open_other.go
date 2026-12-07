//go:build !windows

package recordinglibrary

import (
	"errors"
	"io"
	"os"
	"sync"
	"syscall"
)

type lockedRecordingHandle struct {
	mu   sync.Mutex
	file *os.File
}

// openLockedRecording opens path read-only without following symlinks, acquires an
// advisory shared flock so Library eviction/writers see an active reader, and checks
// the file's regular status, link count, and immutable identity against expected.
//
// OS limitation: unlike Windows FILE_SHARE_READ, POSIX/Unix does not enforce mandatory
// open-file share modes at the kernel VFS layer, so external uncooperative processes
// can still unlink, rename, or write to the file despite the open descriptor and flock.
func openLockedRecording(path string, expected fileIdentity) (io.Closer, error) {
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		return nil, mapOtherOpenError(err)
	}
	file := os.NewFile(uintptr(fd), path)
	if err := syscall.Flock(int(file.Fd()), syscall.LOCK_SH|syscall.LOCK_NB); err != nil {
		_ = file.Close()
		if errors.Is(err, syscall.EWOULDBLOCK) || errors.Is(err, syscall.EAGAIN) {
			return nil, ErrActiveStage
		}
		return nil, err
	}
	meta, err := safeStatOpenedFile(file)
	if err != nil {
		_ = releaseLockedFile(file)
		return nil, err
	}
	if !meta.identity().matches(expected) {
		_ = releaseLockedFile(file)
		return nil, ErrFileChanged
	}
	return &lockedRecordingHandle{file: file}, nil
}

func safeStatOpenedFile(file *os.File) (safeFileMeta, error) {
	info, err := file.Stat()
	if err != nil {
		return safeFileMeta{}, err
	}
	return readSafeStat(info)
}

func mapOtherOpenError(err error) error {
	if errors.Is(err, syscall.ELOOP) {
		return ErrUnsafePath
	}
	if errors.Is(err, os.ErrNotExist) {
		return ErrNotOwned
	}
	return err
}

func releaseLockedFile(file *os.File) error {
	if file == nil {
		return nil
	}
	_ = syscall.Flock(int(file.Fd()), syscall.LOCK_UN)
	return file.Close()
}

func (h *lockedRecordingHandle) Close() error {
	if h == nil {
		return nil
	}
	h.mu.Lock()
	defer h.mu.Unlock()
	if h.file == nil {
		return nil
	}
	err := releaseLockedFile(h.file)
	h.file = nil
	return err
}
