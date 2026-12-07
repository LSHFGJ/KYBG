package recordinglibrary

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const maxAllocateAttempts = 32

var (
	// ErrInvalidOptions reports missing or invalid Library configuration.
	ErrInvalidOptions = errors.New("recordinglibrary: invalid options")
	// ErrNoSpace reports that quota or reserve space cannot be met without deleting pinned, active, or unowned files.
	ErrNoSpace = errors.New("recordinglibrary: insufficient space for quota")
	// ErrNotOwned reports a path outside the library or not owned by recordinglibrary.
	ErrNotOwned = errors.New("recordinglibrary: path is not an owned recording")
	// ErrUnsafePath reports a symlink, Windows reparse point, non-regular file, or hardlink (nlink > 1).
	ErrUnsafePath = errors.New("recordinglibrary: unsafe symlink, reparse point, or hardlink")
	// ErrActiveStage reports that a staged file still has an active writer lock.
	ErrActiveStage = errors.New("recordinglibrary: stage has an active writer")
	// ErrLibraryClosed reports an operation attempted on a closed Library.
	ErrLibraryClosed = errors.New("recordinglibrary: library closed")
	// ErrFileChanged reports that a file's immutable identity (dev/ino/size/mtime) changed before deletion.
	ErrFileChanged = errors.New("recordinglibrary: file identity changed before operation")

	errLockBusy = errors.New("recordinglibrary: lock busy")
)

// Options configures a recording library instance.
type Options struct {
	Root         string
	MaxBytes     uint64
	ReserveBytes uint64
}

// Info describes a completed recording being published into the library.
type Info struct {
	Start               time.Time
	FrameOriginUnixNano int64
	Match               bool
	MatchID             string
	Mode                string
	Map                 string
}

// Library manages staging, atomic publication, pinning, quota maintenance, and recent enumeration.
type Library struct {
	root         string
	maxBytes     uint64
	reserveBytes uint64
	mu           sync.Mutex
	closed       bool
	leases       map[string]*fileLock
}

// Open initializes the library directory layout under options.Root and recovers unlocked completed stages.
func Open(options Options) (*Library, error) {
	if strings.TrimSpace(options.Root) == "" {
		return nil, ErrInvalidOptions
	}
	absRoot, err := filepath.Abs(filepath.Clean(options.Root))
	if err != nil {
		return nil, err
	}
	if err := ensureLayout(absRoot); err != nil {
		return nil, err
	}
	lib := &Library{
		root:         absRoot,
		maxBytes:     options.MaxBytes,
		reserveBytes: options.ReserveBytes,
		leases:       make(map[string]*fileLock),
	}
	err = lib.withLibraryLock(func() error {
		if err := lib.recoverStagesLocked(); err != nil {
			return err
		}
		_, err := reconcileRecords(lib.root)
		return err
	})
	if err != nil {
		return nil, err
	}
	return lib, nil
}

// Close releases any held in-process stage leases without deleting staged files.
func (l *Library) Close() error {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.closed {
		return nil
	}
	l.closed = true
	var firstErr error
	for id, lease := range l.leases {
		if err := lease.release(); err != nil && firstErr == nil {
			firstErr = err
		}
		delete(l.leases, id)
	}
	return firstErr
}

// Allocate reserves a unique, not-yet-existing stage output path for the native recorder.
func (l *Library) Allocate(now time.Time) (string, error) {
	var stagePath string
	err := l.withLibraryLock(func() error {
		if err := ensureLayout(l.root); err != nil {
			return err
		}
		var err error
		stagePath, err = l.allocateStageLocked(now)
		return err
	})
	return stagePath, err
}

func (l *Library) allocateStageLocked(now time.Time) (string, error) {
	for range maxAllocateAttempts {
		stageID, err := newStageID(now)
		if err != nil {
			return "", err
		}
		stagePath := filepath.Join(l.root, metaDirName, stageDirName, stageID+".mp4")
		partialPath := filepath.Join(l.root, metaDirName, stageDirName, stageID+".partial")
		leasePath := filepath.Join(l.root, metaDirName, leasesDirName, stageID+".lock")
		if _, err := os.Lstat(stagePath); !errors.Is(err, os.ErrNotExist) {
			continue
		}
		if _, err := os.Lstat(partialPath); !errors.Is(err, os.ErrNotExist) {
			continue
		}
		if _, err := os.Lstat(leasePath); !errors.Is(err, os.ErrNotExist) {
			continue
		}
		lease, err := acquireFileLock(leasePath, true)
		if err != nil {
			continue
		}
		if _, err := os.Lstat(stagePath); !errors.Is(err, os.ErrNotExist) {
			_ = lease.release()
			continue
		}
		l.leases[stageID] = lease
		return stagePath, nil
	}
	return "", errors.New("recordinglibrary: failed to allocate unique stage path")
}

// Pin marks an owned recording as pinned so Maintain will not evict it, returning its stable path.
func (l *Library) Pin(path string) (string, error) {
	return l.setPinned(path, true)
}

// Unpin clears the pinned flag on an owned recording, returning its stable path.
func (l *Library) Unpin(path string) (string, error) {
	return l.setPinned(path, false)
}

func (l *Library) setPinned(path string, pinned bool) (string, error) {
	var canonical string
	err := l.withLibraryLock(func() error {
		abs, _, err := resolveUnderRoot(l.root, path)
		if err != nil {
			return err
		}
		meta, err := inspectSafeFile(abs)
		if err != nil {
			return err
		}
		entries, err := reconcileRecords(l.root)
		if err != nil {
			return err
		}
		canonical, err = l.updatePinnedEntry(entries, meta, pinned)
		return err
	})
	return canonical, err
}

func (l *Library) updatePinnedEntry(entries []managedEntry, meta safeFileMeta, pinned bool) (string, error) {
	for _, entry := range entries {
		if !entry.meta.sameFile(meta) {
			continue
		}
		if entry.rec.Pinned != pinned {
			entry.rec.Pinned = pinned
			if err := writeRecordAtomic(l.root, entry.rec); err != nil {
				return "", err
			}
		}
		return entry.abs, nil
	}
	return "", ErrNotOwned
}

// Recent returns owned playable recording paths ordered newest first.
func (l *Library) Recent() ([]string, error) {
	var paths []string
	err := l.withLibraryLock(func() error {
		entries, err := reconcileRecords(l.root)
		if err != nil {
			return err
		}
		sortNewestFirst(entries)
		paths = make([]string, 0, len(entries))
		for _, entry := range entries {
			if entry.meta.size == 0 {
				continue
			}
			paths = append(paths, entry.abs)
		}
		return nil
	})
	return paths, err
}

func (l *Library) withLibraryLock(fn func() error) error {
	l.mu.Lock()
	defer l.mu.Unlock()
	if l.closed {
		return ErrLibraryClosed
	}
	if err := ensureSafeDir(l.root); err != nil {
		return err
	}
	metaDir := filepath.Join(l.root, metaDirName)
	if err := ensureSafeDir(metaDir); err != nil {
		return err
	}
	lockPath := filepath.Join(metaDir, libraryLockName)
	lock, err := acquireFileLock(lockPath, false)
	if err != nil {
		return err
	}
	defer func() { _ = lock.release() }()
	return fn()
}
