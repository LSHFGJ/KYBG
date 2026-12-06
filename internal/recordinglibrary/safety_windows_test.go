//go:build windows

package recordinglibrary_test

import (
	"errors"
	"os/exec"
	"path/filepath"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"golang.org/x/sys/windows"
)

func openExclusiveWindowsStage(t *testing.T, stage string) windows.Handle {
	t.Helper()
	ptr, err := windows.UTF16PtrFromString(stage)
	if err != nil {
		t.Fatalf("UTF16PtrFromString failed: %v", err)
	}
	handle, err := windows.CreateFile(
		ptr,
		windows.GENERIC_READ|windows.GENERIC_WRITE,
		0,
		nil,
		windows.CREATE_NEW,
		windows.FILE_ATTRIBUTE_NORMAL,
		0,
	)
	if err != nil {
		t.Fatalf("CreateFile exclusive failed: %v", err)
	}
	payload := []byte("windows-streaming-mp4")
	var written uint32
	if err := windows.WriteFile(handle, payload, &written, nil); err != nil {
		_ = windows.CloseHandle(handle)
		t.Fatalf("WriteFile failed: %v", err)
	}
	return handle
}

func TestActiveWriterWindowsHandlePreventsPublishAndRecovery(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 19, 0, 0, 0, time.UTC)
	stage, err := lib.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	handle := openExclusiveWindowsStage(t, stage)
	if _, err := lib.Publish(stage, recordinglibrary.Info{Start: ts, Match: true}); !errors.Is(err, recordinglibrary.ErrActiveStage) {
		_ = windows.CloseHandle(handle)
		t.Fatalf("expected ErrActiveStage while exclusive handle held, got %v", err)
	}
	if err := lib.Abandon(stage); !errors.Is(err, recordinglibrary.ErrActiveStage) {
		_ = windows.CloseHandle(handle)
		t.Fatalf("expected ErrActiveStage abandoning active writer, got %v", err)
	}
	_ = lib.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	if err := lib2.Maintain(); err != nil {
		_ = windows.CloseHandle(handle)
		t.Fatalf("Maintain failed: %v", err)
	}
	assertExists(t, stage)

	_ = windows.CloseHandle(handle)
	if err := lib2.Maintain(); err != nil {
		t.Fatalf("Maintain after writer close failed: %v", err)
	}
	assertMissing(t, stage)
	recent, err := lib2.Recent()
	if err != nil || len(recent) != 1 {
		t.Fatalf("expected 1 recovered clip after writer closed, got recent=%v err=%v", recent, err)
	}
}

func TestWindowsJunctionReparsePointRejected(t *testing.T) {
	target := t.TempDir()
	junction := filepath.Join(t.TempDir(), "junction-root")
	cmd := exec.Command("cmd.exe", "/C", "mklink", "/J", junction, target)
	if out, err := cmd.CombinedOutput(); err != nil {
		t.Fatalf("mklink /J failed: %v (%s)", err, string(out))
	}
	if _, err := recordinglibrary.Open(recordinglibrary.Options{Root: junction}); !errors.Is(err, recordinglibrary.ErrUnsafePath) {
		t.Fatalf("expected ErrUnsafePath for NTFS junction root, got %v", err)
	}
}

func TestLiveWriterPartialNotReclaimedAndCountedWindows(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 10})
	stage, err := lib1.Allocate(time.Date(2026, 12, 6, 19, 10, 0, 0, time.UTC))
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	partial := partialPathForStage(stage)
	handle := openExclusiveWindowsStage(t, partial)
	_ = lib1.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 10})
	if err := lib2.Maintain(); !errors.Is(err, recordinglibrary.ErrNoSpace) {
		_ = windows.CloseHandle(handle)
		t.Fatalf("expected ErrNoSpace for live 21-byte .partial > 10, got %v", err)
	}
	assertExists(t, partial)

	_ = windows.CloseHandle(handle)
	if err := lib2.Maintain(); err != nil {
		t.Fatalf("Maintain after writer close failed: %v", err)
	}
	assertMissing(t, partial)
}
