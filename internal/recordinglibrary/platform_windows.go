//go:build windows

package recordinglibrary

import (
	"errors"
	"fmt"
	"os"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

type fileLock struct {
	handle windows.Handle
}

type safeFileMeta struct {
	size    uint64
	modTime time.Time
	vol     uint32
	idxHigh uint32
	idxLow  uint32
}

func (m safeFileMeta) sameFile(other safeFileMeta) bool {
	return m.vol == other.vol && m.idxHigh == other.idxHigh && m.idxLow == other.idxLow
}

func (m safeFileMeta) fileID() string {
	return fmt.Sprintf("win:%08x:%08x:%08x", m.vol, m.idxHigh, m.idxLow)
}

func (m safeFileMeta) identity() fileIdentity {
	return fileIdentity{
		fileID:          m.fileID(),
		size:            m.size,
		modTimeUnixNano: m.modTime.UnixNano(),
	}
}

func diskFreeBytes(dir string) (uint64, error) {
	ptr, err := windows.UTF16PtrFromString(dir)
	if err != nil {
		return 0, err
	}
	var free uint64
	if err := windows.GetDiskFreeSpaceEx(ptr, &free, nil, nil); err != nil {
		return 0, err
	}
	return free, nil
}

func acquireFileLock(path string, nonBlocking bool) (*fileLock, error) {
	ptr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return nil, err
	}
	handle, err := windows.CreateFile(
		ptr,
		windows.GENERIC_READ|windows.GENERIC_WRITE,
		windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE|windows.FILE_SHARE_DELETE,
		nil,
		windows.OPEN_ALWAYS,
		windows.FILE_ATTRIBUTE_NORMAL|windows.FILE_FLAG_OPEN_REPARSE_POINT,
		0,
	)
	if err != nil {
		return nil, err
	}
	if err := lockHandle(handle, nonBlocking); err != nil {
		_ = windows.CloseHandle(handle)
		return nil, err
	}
	return &fileLock{handle: handle}, nil
}

func lockHandle(handle windows.Handle, nonBlocking bool) error {
	flags := uint32(windows.LOCKFILE_EXCLUSIVE_LOCK)
	if nonBlocking {
		flags |= windows.LOCKFILE_FAIL_IMMEDIATELY
	}
	var ol windows.Overlapped
	err := windows.LockFileEx(handle, flags, 0, 1, 0, &ol)
	if errors.Is(err, windows.ERROR_LOCK_VIOLATION) {
		return errLockBusy
	}
	return err
}

func (l *fileLock) release() error {
	if l == nil || l.handle == 0 || l.handle == windows.InvalidHandle {
		return nil
	}
	var ol windows.Overlapped
	_ = windows.UnlockFileEx(l.handle, 0, 1, 0, &ol)
	err := windows.CloseHandle(l.handle)
	l.handle = windows.InvalidHandle
	return err
}

func checkDirSafe(path string) error {
	ptr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return err
	}
	handle, err := windows.CreateFile(
		ptr,
		windows.FILE_READ_ATTRIBUTES,
		windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE|windows.FILE_SHARE_DELETE,
		nil,
		windows.OPEN_EXISTING,
		windows.FILE_FLAG_BACKUP_SEMANTICS|windows.FILE_FLAG_OPEN_REPARSE_POINT,
		0,
	)
	if err != nil {
		return err
	}
	defer func() { _ = windows.CloseHandle(handle) }()
	var info windows.ByHandleFileInformation
	if err := windows.GetFileInformationByHandle(handle, &info); err != nil {
		return err
	}
	if info.FileAttributes&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0 {
		return ErrUnsafePath
	}
	if info.FileAttributes&windows.FILE_ATTRIBUTE_DIRECTORY == 0 {
		return errors.New("recordinglibrary: path is not a directory")
	}
	return nil
}

func inspectSafeFile(path string) (safeFileMeta, error) {
	ptr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return safeFileMeta{}, err
	}
	handle, err := windows.CreateFile(
		ptr,
		windows.FILE_READ_ATTRIBUTES,
		windows.FILE_SHARE_READ|windows.FILE_SHARE_WRITE|windows.FILE_SHARE_DELETE,
		nil,
		windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT,
		0,
	)
	if err != nil {
		return safeFileMeta{}, err
	}
	defer func() { _ = windows.CloseHandle(handle) }()
	return readSafeHandleMeta(handle)
}

func readSafeHandleMeta(handle windows.Handle) (safeFileMeta, error) {
	var info windows.ByHandleFileInformation
	if err := windows.GetFileInformationByHandle(handle, &info); err != nil {
		return safeFileMeta{}, err
	}
	if info.FileAttributes&(windows.FILE_ATTRIBUTE_REPARSE_POINT|windows.FILE_ATTRIBUTE_DIRECTORY) != 0 {
		return safeFileMeta{}, ErrUnsafePath
	}
	if info.NumberOfLinks > 1 {
		return safeFileMeta{}, ErrUnsafePath
	}
	size := (uint64(info.FileSizeHigh) << 32) | uint64(info.FileSizeLow)
	mod := time.Unix(0, info.LastWriteTime.Nanoseconds())
	return safeFileMeta{
		size:    size,
		modTime: mod,
		vol:     info.VolumeSerialNumber,
		idxHigh: info.FileIndexHigh,
		idxLow:  info.FileIndexLow,
	}, nil
}

func isActiveWriter(path string) (bool, error) {
	ptr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return false, err
	}
	handle, err := windows.CreateFile(
		ptr,
		windows.GENERIC_READ|windows.GENERIC_WRITE,
		0,
		nil,
		windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT,
		0,
	)
	if err != nil {
		if errors.Is(err, windows.ERROR_SHARING_VIOLATION) || errors.Is(err, windows.ERROR_LOCK_VIOLATION) {
			return true, nil
		}
		if errors.Is(err, os.ErrNotExist) || errors.Is(err, windows.ERROR_FILE_NOT_FOUND) {
			return false, os.ErrNotExist
		}
		return false, err
	}
	_ = windows.CloseHandle(handle)
	return false, nil
}

func moveNoOverwrite(src, dst string) error {
	srcPtr, err := windows.UTF16PtrFromString(src)
	if err != nil {
		return err
	}
	dstPtr, err := windows.UTF16PtrFromString(dst)
	if err != nil {
		return err
	}
	err = windows.MoveFileEx(srcPtr, dstPtr, 0)
	if errors.Is(err, windows.ERROR_FILE_EXISTS) || errors.Is(err, windows.ERROR_ALREADY_EXISTS) {
		return os.ErrExist
	}
	return err
}

func replaceFileAtomic(src, dst string) error {
	srcPtr, err := windows.UTF16PtrFromString(src)
	if err != nil {
		return err
	}
	dstPtr, err := windows.UTF16PtrFromString(dst)
	if err != nil {
		return err
	}
	return windows.MoveFileEx(srcPtr, dstPtr, windows.MOVEFILE_REPLACE_EXISTING)
}

func safeRemoveFile(path string) error {
	return safeRemoveWithCheck(path, nil)
}

func safeRemoveMatched(path string, expected fileIdentity) error {
	return safeRemoveWithCheck(path, &expected)
}

func safeRemoveWithCheck(path string, expected *fileIdentity) error {
	ptr, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return err
	}
	handle, err := windows.CreateFile(
		ptr,
		windows.DELETE|windows.FILE_READ_ATTRIBUTES,
		0,
		nil,
		windows.OPEN_EXISTING,
		windows.FILE_FLAG_OPEN_REPARSE_POINT,
		0,
	)
	if err != nil {
		return err
	}
	meta, metaErr := readSafeHandleMeta(handle)
	if metaErr != nil {
		_ = windows.CloseHandle(handle)
		return metaErr
	}
	if expected != nil && !meta.identity().matches(*expected) {
		_ = windows.CloseHandle(handle)
		return ErrFileChanged
	}
	disp := byte(1)
	err = windows.SetFileInformationByHandle(handle, windows.FileDispositionInfo, &disp, uint32(unsafe.Sizeof(disp)))
	_ = windows.CloseHandle(handle)
	return err
}
