//go:build windows

package recordinglibrary_test

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestLockRecordingShareReadDeniesModifyDeleteRenameWindows(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 50, 0, 0, time.UTC)

	clip := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("win-locked-data"))
	rec, closer, err := lib.LockRecording(clip.ID)
	if err != nil {
		t.Fatalf("LockRecording failed: %v", err)
	}
	assertRecordingEqual(t, rec, clip)

	if f, openErr := os.OpenFile(rec.Path, os.O_WRONLY, 0); openErr == nil {
		_ = f.Close()
		_ = closer.Close()
		t.Fatalf("expected write open to fail while FILE_SHARE_READ lock held")
	}
	if rmErr := os.Remove(rec.Path); rmErr == nil {
		_ = closer.Close()
		t.Fatalf("expected delete to fail while FILE_SHARE_READ lock held")
	}
	renamed := filepath.Join(filepath.Dir(rec.Path), "renamed.mp4")
	if renErr := os.Rename(rec.Path, renamed); renErr == nil {
		_ = closer.Close()
		t.Fatalf("expected rename to fail while FILE_SHARE_READ lock held")
	}

	if err := closer.Close(); err != nil {
		t.Fatalf("closer.Close failed: %v", err)
	}
	if err := os.Remove(rec.Path); err != nil {
		t.Fatalf("expected delete after Close to succeed, got %v", err)
	}
}

func TestLockRecordingRejectsReparsePointWindows(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 55, 0, 0, time.UTC)

	clip := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("win-sym-data"))
	outside := filepath.Join(t.TempDir(), "outside.mp4")
	if err := os.WriteFile(outside, []byte("win-sym-data"), 0o600); err != nil {
		t.Fatalf("write outside failed: %v", err)
	}
	if err := os.Remove(clip.Path); err != nil {
		t.Fatalf("remove clip failed: %v", err)
	}
	if err := os.Symlink(outside, clip.Path); err != nil {
		t.Skipf("symlink privilege unavailable on Windows: %v", err)
	}
	if _, _, err := lib.LockRecording(clip.ID); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for reparse point clip, got %v", err)
	}
}
