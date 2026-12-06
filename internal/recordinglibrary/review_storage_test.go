package recordinglibrary_test

import (
	"bytes"
	"errors"
	"os"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func mustLoadReview(t *testing.T, lib *recordinglibrary.Library, id string, want []byte) []byte {
	t.Helper()
	got, err := lib.LoadReview(id)
	if err != nil {
		t.Fatalf("LoadReview(%s) failed: %v", id, err)
	}
	if !bytes.Equal(got, want) {
		t.Fatalf("LoadReview(%s) = %q, want %q", id, string(got), string(want))
	}
	return got
}

func TestLoadAndSaveReviewCAS(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 18, 0, 0, 0, time.UTC)

	clip := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true, Map: "Erangel"}, []byte("review-media"))
	initial := mustLoadReview(t, lib, clip.ID, nil)

	first := []byte(`{"version":1,"notes":"first"}`)
	if err := lib.SaveReview(clip.ID, recordinglibrary.ReviewUpdate{Before: initial, After: first}); err != nil {
		t.Fatalf("SaveReview first failed: %v", err)
	}
	loaded := mustLoadReview(t, lib, clip.ID, first)

	second := []byte(`{"version":1,"notes":"second"}`)
	if err := lib.SaveReview(clip.ID, recordinglibrary.ReviewUpdate{Before: initial, After: second}); !errors.Is(err, recordinglibrary.ErrReviewChanged) {
		t.Fatalf("expected ErrReviewChanged for stale Before, got %v", err)
	}
	if err := lib.SaveReview(clip.ID, recordinglibrary.ReviewUpdate{Before: loaded, After: second}); err != nil {
		t.Fatalf("SaveReview second failed: %v", err)
	}
	mustLoadReview(t, lib, clip.ID, second)

	got, err := lib.Recording(clip.ID)
	if err != nil {
		t.Fatalf("Recording after SaveReview failed: %v", err)
	}
	assertRecordingEqual(t, got, clip)
}

func TestSaveAndLoadReviewValidationGuards(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 18, 5, 0, 0, time.UTC)

	clip := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("guard-media"))
	for _, bad := range [][]byte{nil, []byte("[]"), []byte(`{"bad"`)} {
		if err := lib.SaveReview(clip.ID, recordinglibrary.ReviewUpdate{After: bad}); !errors.Is(err, recordinglibrary.ErrInvalidReview) {
			t.Fatalf("SaveReview(%q) = %v, want ErrInvalidReview", string(bad), err)
		}
	}
	oversized := append([]byte(`{"pad":"`), bytes.Repeat([]byte("a"), recordinglibrary.MaxReviewBytes)...)
	oversized = append(oversized, []byte(`"}`)...)
	if err := lib.SaveReview(clip.ID, recordinglibrary.ReviewUpdate{After: oversized}); !errors.Is(err, recordinglibrary.ErrInvalidReview) {
		t.Fatalf("expected ErrInvalidReview for oversized payload, got %v", err)
	}

	if err := os.WriteFile(clip.Path, []byte("tampered"), 0o600); err != nil {
		t.Fatalf("tamper failed: %v", err)
	}
	if _, err := lib.LoadReview(clip.ID); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned loading tampered clip, got %v", err)
	}
	if err := lib.SaveReview(clip.ID, recordinglibrary.ReviewUpdate{After: []byte(`{"ok":true}`)}); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned saving tampered clip, got %v", err)
	}
}
