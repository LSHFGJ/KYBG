package recordinglibrary_test

import (
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestLockRecordingNilClosedAndInvalid(t *testing.T) {
	var nilLib *recordinglibrary.Library
	if _, _, err := nilLib.LockRecording("id"); !errors.Is(err, recordinglibrary.ErrLibraryClosed) {
		t.Fatalf("expected ErrLibraryClosed for nil LockRecording, got %v", err)
	}

	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 0, 0, 0, time.UTC)

	stage, err := lib.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if err := os.WriteFile(stage, []byte("staged"), 0o600); err != nil {
		t.Fatalf("write stage failed: %v", err)
	}
	empty := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(time.Second)}, nil)

	for _, id := range []string{"", " ", "../escape", "missing", recordingIDFromStage(stage), empty.ID} {
		if _, _, err := lib.LockRecording(id); !errors.Is(err, recordinglibrary.ErrNotOwned) {
			t.Fatalf("LockRecording(%q) = %v, want ErrNotOwned", id, err)
		}
	}

	if err := lib.Close(); err != nil {
		t.Fatalf("Close failed: %v", err)
	}
	if _, _, err := lib.LockRecording("missing"); !errors.Is(err, recordinglibrary.ErrLibraryClosed) {
		t.Fatalf("expected ErrLibraryClosed after Close, got %v", err)
	}
}

func TestLockRecordingMetadataConcurrentReadersAndIdempotentClose(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 10, 0, 0, time.UTC)

	want := publishWithID(t, lib, recordinglibrary.Info{
		Start: ts, Match: true, MatchID: "match-123", Mode: "Squad", Map: "Erangel",
	}, []byte("playable-mp4-data"))

	got1, closer1, err := lib.LockRecording(want.ID)
	if err != nil {
		t.Fatalf("first LockRecording failed: %v", err)
	}
	assertRecordingEqual(t, got1, want)

	got2, closer2, err := lib.LockRecording(want.ID)
	if err != nil {
		_ = closer1.Close()
		t.Fatalf("second concurrent LockRecording failed: %v", err)
	}
	assertRecordingEqual(t, got2, want)

	data, err := os.ReadFile(got1.Path)
	if err != nil || string(data) != "playable-mp4-data" {
		_ = closer2.Close()
		_ = closer1.Close()
		t.Fatalf("expected shared read while locked, got data=%q err=%v", string(data), err)
	}

	if err := closer2.Close(); err != nil {
		_ = closer1.Close()
		t.Fatalf("closer2.Close failed: %v", err)
	}
	if err := closer1.Close(); err != nil {
		t.Fatalf("closer1.Close failed: %v", err)
	}
	if err := closer1.Close(); err != nil {
		t.Fatalf("idempotent closer1.Close failed: %v", err)
	}
}

func TestLockRecordingPreventsQuotaEvictionWhileHeld(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 12})
	base := time.Date(2026, 12, 6, 17, 20, 0, 0, time.UTC)

	c1 := publishWithID(t, lib, recordinglibrary.Info{Start: base, Match: true}, []byte("1234567890"))
	c2 := publishWithID(t, lib, recordinglibrary.Info{Start: base.Add(time.Minute), Match: false}, []byte("abcdefghij"))

	_, closer, err := lib.LockRecording(c1.ID)
	if err != nil {
		t.Fatalf("LockRecording failed: %v", err)
	}
	if err := lib.Maintain(); err != nil {
		_ = closer.Close()
		t.Fatalf("Maintain while c1 locked failed: %v", err)
	}
	assertExists(t, c1.Path)
	assertMissing(t, c2.Path)

	if err := closer.Close(); err != nil {
		t.Fatalf("closer.Close failed: %v", err)
	}
	publishWithID(t, lib, recordinglibrary.Info{Start: base.Add(2 * time.Minute), Match: true}, []byte("klmnopqrst"))
	if err := lib.Maintain(); err != nil {
		t.Fatalf("Maintain after closer released failed: %v", err)
	}
	assertMissing(t, c1.Path)
}

func TestLockRecordingRejectsMissingTamperedAndHardlinked(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 17, 30, 0, 0, time.UTC)

	deleted := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("deleted"))
	tampered := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(time.Minute), Match: true}, []byte("tampered"))
	hardlinked := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(2 * time.Minute), Match: true}, []byte("hardlink"))

	if err := os.Remove(deleted.Path); err != nil {
		t.Fatalf("remove failed: %v", err)
	}
	if err := os.WriteFile(tampered.Path, []byte("tampered-modified"), 0o600); err != nil {
		t.Fatalf("tamper write failed: %v", err)
	}
	if err := os.Link(hardlinked.Path, filepath.Join(t.TempDir(), "copy.mp4")); err != nil {
		t.Skipf("hardlink unsupported: %v", err)
	}

	for _, id := range []string{deleted.ID, tampered.ID, hardlinked.ID} {
		if _, _, err := lib.LockRecording(id); !errors.Is(err, recordinglibrary.ErrNotOwned) {
			t.Fatalf("LockRecording(%q) = %v, want ErrNotOwned", id, err)
		}
	}
}
