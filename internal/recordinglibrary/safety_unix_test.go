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

func openLockedStage(t *testing.T, stage string) *os.File {
	t.Helper()
	f, err := os.OpenFile(stage, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		t.Fatalf("open stage failed: %v", err)
	}
	if _, err := f.WriteString("streaming-mp4"); err != nil {
		_ = f.Close()
		t.Fatalf("write stage failed: %v", err)
	}
	if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		_ = f.Close()
		t.Fatalf("flock failed: %v", err)
	}
	return f
}

func TestActiveWriterFlockPreventsPublishAndRecovery(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 0, 0, 0, time.UTC)
	stage, err := lib.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	f := openLockedStage(t, stage)
	if _, err := lib.Publish(stage, recordinglibrary.Info{Start: ts, Match: true}); !errors.Is(err, recordinglibrary.ErrActiveStage) {
		_ = f.Close()
		t.Fatalf("expected ErrActiveStage while writer flock held, got %v", err)
	}
	_ = lib.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	if err := lib2.Maintain(); err != nil {
		_ = f.Close()
		t.Fatalf("Maintain failed: %v", err)
	}
	assertExists(t, stage)

	_ = syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
	_ = f.Close()
	if err := lib2.Maintain(); err != nil {
		t.Fatalf("Maintain after writer release failed: %v", err)
	}
	assertMissing(t, stage)
	recent, err := lib2.Recent()
	if err != nil || len(recent) != 1 {
		t.Fatalf("expected 1 recovered clip after writer finished, got recent=%v err=%v", recent, err)
	}
}

func TestSymlinkRootRejectedUnix(t *testing.T) {
	target := t.TempDir()
	linkRoot := filepath.Join(t.TempDir(), "symroot")
	if err := os.Symlink(target, linkRoot); err != nil {
		t.Fatalf("symlink failed: %v", err)
	}
	if _, err := recordinglibrary.Open(recordinglibrary.Options{Root: linkRoot}); !errors.Is(err, recordinglibrary.ErrUnsafePath) {
		t.Fatalf("expected ErrUnsafePath for symlink root, got %v", err)
	}
}

func TestLiveWriterPartialNotReclaimedAndCountedUnix(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 10})
	stage, err := lib1.Allocate(time.Date(2026, 12, 6, 19, 10, 0, 0, time.UTC))
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	partial := partialPathForStage(stage)
	f := openLockedStage(t, partial)
	_ = lib1.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 10})
	if err := lib2.Maintain(); !errors.Is(err, recordinglibrary.ErrNoSpace) {
		_ = f.Close()
		t.Fatalf("expected ErrNoSpace for live 13-byte .partial > 10, got %v", err)
	}
	assertExists(t, partial)

	_ = syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
	_ = f.Close()
	if err := lib2.Maintain(); err != nil {
		t.Fatalf("Maintain after writer release failed: %v", err)
	}
	assertMissing(t, partial)
}
