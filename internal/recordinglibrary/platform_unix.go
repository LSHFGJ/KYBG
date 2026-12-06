//go:build !windows

package recordinglibrary

import (
	"errors"
	"fmt"
	"os"
	"syscall"
	"time"
)

type fileLock struct {
	file *os.File
}

type safeFileMeta struct {
	size    uint64
	modTime time.Time
	dev     uint64
	ino     uint64
}

func (m safeFileMeta) sameFile(other safeFileMeta) bool {
	return m.dev == other.dev && m.ino == other.ino
}

func (m safeFileMeta) fileID() string {
	return fmt.Sprintf("unix:%d:%d", m.dev, m.ino)
}

func (m safeFileMeta) identity() fileIdentity {
	return fileIdentity{
		fileID:          m.fileID(),
		size:            m.size,
		modTimeUnixNano: m.modTime.UnixNano(),
	}
}

func diskFreeBytes(dir string) (uint64, error) {
	var stat syscall.Statfs_t
	if err := syscall.Statfs(dir, &stat); err != nil {
		return 0, err
	}
	if stat.Bavail <= 0 || stat.Bsize <= 0 {
		return 0, nil
	}
	return uint64(stat.Bavail) * uint64(stat.Bsize), nil
}

func acquireFileLock(path string, nonBlocking bool) (*fileLock, error) {
	fd, err := syscall.Open(path, syscall.O_CREAT|syscall.O_RDWR|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0o600)
	if err != nil {
		if errors.Is(err, syscall.ELOOP) {
			return nil, ErrUnsafePath
		}
		return nil, err
	}
	file := os.NewFile(uintptr(fd), path)
	how := syscall.LOCK_EX
	if nonBlocking {
		how |= syscall.LOCK_NB
	}
	if err := syscall.Flock(int(file.Fd()), how); err != nil {
		_ = file.Close()
		if errors.Is(err, syscall.EWOULDBLOCK) || errors.Is(err, syscall.EAGAIN) {
			return nil, errLockBusy
		}
		return nil, err
	}
	return &fileLock{file: file}, nil
}

func (l *fileLock) release() error {
	if l == nil || l.file == nil {
		return nil
	}
	_ = syscall.Flock(int(l.file.Fd()), syscall.LOCK_UN)
	err := l.file.Close()
	l.file = nil
	return err
}

func checkDirSafe(path string) error {
	info, err := os.Lstat(path)
	if err != nil {
		return err
	}
	if info.Mode()&os.ModeSymlink != 0 {
		return ErrUnsafePath
	}
	if !info.IsDir() {
		return errors.New("recordinglibrary: path is not a directory")
	}
	return nil
}

func inspectSafeFile(path string) (safeFileMeta, error) {
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		if errors.Is(err, syscall.ELOOP) {
			return safeFileMeta{}, ErrUnsafePath
		}
		return safeFileMeta{}, err
	}
	file := os.NewFile(uintptr(fd), path)
	defer func() { _ = file.Close() }()
	info, err := file.Stat()
	if err != nil {
		return safeFileMeta{}, err
	}
	return readSafeStat(info)
}

func readSafeStat(info os.FileInfo) (safeFileMeta, error) {
	if !info.Mode().IsRegular() {
		return safeFileMeta{}, ErrUnsafePath
	}
	st, ok := info.Sys().(*syscall.Stat_t)
	if !ok {
		return safeFileMeta{}, errors.New("recordinglibrary: missing unix stat metadata")
	}
	if st.Nlink > 1 {
		return safeFileMeta{}, ErrUnsafePath
	}
	return safeFileMeta{
		size:    uint64(info.Size()),
		modTime: info.ModTime(),
		dev:     uint64(st.Dev),
		ino:     st.Ino,
	}, nil
}

func isActiveWriter(path string) (bool, error) {
	fd, err := syscall.Open(path, syscall.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_CLOEXEC, 0)
	if err != nil {
		if errors.Is(err, syscall.ELOOP) {
			return false, ErrUnsafePath
		}
		return false, err
	}
	defer func() { _ = syscall.Close(fd) }()
	err = syscall.Flock(fd, syscall.LOCK_EX|syscall.LOCK_NB)
	if err != nil {
		if errors.Is(err, syscall.EWOULDBLOCK) || errors.Is(err, syscall.EAGAIN) {
			return true, nil
		}
		return false, err
	}
	_ = syscall.Flock(fd, syscall.LOCK_UN)
	return false, nil
}

func moveNoOverwrite(src, dst string) error {
	if err := os.Link(src, dst); err != nil {
		return err
	}
	if err := os.Remove(src); err != nil {
		_ = os.Remove(dst)
		return err
	}
	return nil
}

func replaceFileAtomic(src, dst string) error {
	return os.Rename(src, dst)
}

func safeRemoveFile(path string) error {
	if _, err := inspectSafeFile(path); err != nil {
		return err
	}
	return os.Remove(path)
}

func safeRemoveMatched(path string, expected fileIdentity) error {
	meta, err := inspectSafeFile(path)
	if err != nil {
		return err
	}
	if !meta.identity().matches(expected) {
		return ErrFileChanged
	}
	linfo, err := os.Lstat(path)
	if err != nil {
		return err
	}
	lmeta, err := readSafeStat(linfo)
	if err != nil {
		return err
	}
	if !lmeta.identity().matches(expected) {
		return ErrFileChanged
	}
	return os.Remove(path)
}
