//go:build windows

package desktop

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"golang.org/x/sys/windows"
)

func TestAutomaticMutexExcludesAndReleases(t *testing.T) {
	first, err := acquireAutomaticMutex()
	if err != nil {
		t.Fatalf("first acquisition: %v", err)
	}
	if duplicate, err := acquireAutomaticMutex(); err == nil {
		_ = windows.CloseHandle(duplicate)
		_ = windows.CloseHandle(first)
		t.Fatal("second acquisition unexpectedly succeeded")
	}
	if err := windows.CloseHandle(first); err != nil {
		t.Fatal(err)
	}
	last, err := acquireAutomaticMutex()
	if err != nil {
		t.Fatalf("acquisition after release: %v", err)
	}
	_ = windows.CloseHandle(last)
}

func TestAutomaticConfig(t *testing.T) {
	custom := t.TempDir()
	a := &app{dir: custom, maxBytes: 20, reserveBytes: 2}
	config, err := a.automaticConfig()
	if err != nil {
		t.Fatal(err)
	}
	if config.RecordingDir != custom || config.MaxBytes != 20 || config.ReserveBytes != 2 {
		t.Fatalf("configuration does not preserve options: %+v", config)
	}
	if filepath.Base(config.RecorderPath) != "kybg-recorder.exe" || !strings.HasSuffix(config.DemosDir, filepath.Join("TslGame", "Saved", "Demos")) {
		t.Fatal("unexpected recorder or demos location")
	}
	a.dir = ""
	config, err = a.automaticConfig()
	if err != nil {
		t.Fatal(err)
	}
	videos, err := windows.KnownFolderPath(windows.FOLDERID_Videos, 0)
	if err != nil || config.RecordingDir != filepath.Join(videos, "KYBG") {
		t.Fatal("default directory does not use the Videos known folder")
	}
}

func TestAutomaticConfigReplayOverride(t *testing.T) {
	replays := t.TempDir()
	a := &app{dir: t.TempDir(), replayDir: replays}
	config, err := a.automaticConfig()
	if err != nil || config.DemosDir != replays {
		t.Fatalf("custom replay directory was not preserved: %v", err)
	}
	a.replayDir = `relative\Demos`
	if _, err := a.automaticConfig(); err == nil {
		t.Fatal("relative replay directory was accepted")
	}
}

func TestAutomaticMessage(t *testing.T) {
	for _, tc := range []struct{ state, detail, want string }{
		{"waiting", "", "Waiting for a match"},
		{"recording", "", "Recording match"},
		{"saved", "", "Recording saved"},
		{"error", "Check storage.", "Automatic recording unavailable: Check storage."},
	} {
		if got := automaticMessage(autorecord.Status{State: tc.state, Detail: tc.detail}); got != tc.want {
			t.Errorf("state %q: want %q, got %q", tc.state, tc.want, got)
		}
	}
}

func createRecording(t *testing.T, options recordinglibrary.Options) string {
	t.Helper()
	lib, err := recordinglibrary.Open(options)
	if err != nil {
		t.Fatal(err)
	}
	now := time.Now()
	stage, err := lib.Allocate(now)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(stage, []byte("test recording"), 0o600); err != nil {
		t.Fatal(err)
	}
	path, err := lib.Publish(stage, recordinglibrary.Info{Start: now, Match: true})
	if err != nil {
		t.Fatal(err)
	}
	if err := lib.Close(); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestPinLatestProtectsFromQuota(t *testing.T) {
	options := recordinglibrary.Options{Root: t.TempDir(), MaxBytes: 5}
	path := createRecording(t, options)
	if err := setPinned(options, path, true); err != nil {
		t.Fatal(err)
	}
	lib, err := recordinglibrary.Open(options)
	if err != nil {
		t.Fatal(err)
	}
	if err := lib.Maintain(); !errors.Is(err, recordinglibrary.ErrNoSpace) {
		t.Fatalf("expected pinned quota protection, got %v", err)
	}
	if err := lib.Close(); err != nil {
		t.Fatal(err)
	}
	if err := setPinned(options, path, false); err != nil {
		t.Fatal(err)
	}
	lib, err = recordinglibrary.Open(options)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = lib.Close() }()
	if err := lib.Maintain(); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(path); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected unpinned file eviction, got %v", err)
	}
}
