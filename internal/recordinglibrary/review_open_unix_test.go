//go:build !windows

package recordinglibrary_test

import (
	"errors"
	"os"
	"path/filepath"
	"syscall"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestLockRecordingRejectsSymlinkUnix(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 40, 0, 0, time.UTC)

	clip := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("symlink-data"))
	outside := filepath.Join(t.TempDir(), "outside.mp4")
	if err := os.WriteFile(outside, []byte("symlink-data"), 0o600); err != nil {
		t.Fatalf("write outside failed: %v", err)
	}
	if err := os.Remove(clip.Path); err != nil {
		t.Fatalf("remove clip failed: %v", err)
	}
	if err := os.Symlink(outside, clip.Path); err != nil {
		t.Fatalf("symlink clip failed: %v", err)
	}
	if _, _, err := lib.LockRecording(clip.ID); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for symlinked clip, got %v", err)
	}
}

func TestLockRecordingBlockedByExclusiveFlockUnix(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 45, 0, 0, time.UTC)

	clip := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("locked-bytes"))
	f, err := os.OpenFile(clip.Path, os.O_RDONLY, 0)
	if err != nil {
		t.Fatalf("open clip failed: %v", err)
	}
	defer func() {
		_ = syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
		_ = f.Close()
	}()
	if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		t.Fatalf("exclusive flock failed: %v", err)
	}
	if _, _, err := lib.LockRecording(clip.ID); !errors.Is(err, recordinglibrary.ErrActiveStage) {
		t.Fatalf("expected ErrActiveStage under exclusive flock, got %v", err)
	}
}
