package recordinglibrary_test

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func recordingIDFromStage(stagePath string) string {
	return strings.TrimSuffix(filepath.Base(stagePath), ".mp4")
}

func publishWithID(t *testing.T, lib *recordinglibrary.Library, info recordinglibrary.Info, payload []byte) recordinglibrary.Recording {
	t.Helper()
	stage, err := lib.Allocate(info.Start)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if err := os.WriteFile(stage, payload, 0o600); err != nil {
		t.Fatalf("write stage failed: %v", err)
	}
	path, err := lib.Publish(stage, info)
	if err != nil {
		t.Fatalf("Publish failed: %v", err)
	}
	return recordinglibrary.Recording{
		ID:    recordingIDFromStage(stage),
		Path:  path,
		Start: info.Start,
		Match: info.Match,
		Mode:  info.Mode,
		Map:   info.Map,
		Size:  uint64(len(payload)),
	}
}

func assertRecordingEqual(t *testing.T, got, want recordinglibrary.Recording) {
	t.Helper()
	if got.ID != want.ID || got.Path != want.Path || !got.Start.Equal(want.Start) ||
		got.Match != want.Match || got.Mode != want.Mode || got.Map != want.Map || got.Size != want.Size {
		t.Fatalf("recording mismatch: got=%+v want=%+v", got, want)
	}
}

func TestRecordingsEmptyNilAndClosed(t *testing.T) {
	var nilLib *recordinglibrary.Library
	if _, err := nilLib.Recordings(); !errors.Is(err, recordinglibrary.ErrLibraryClosed) {
		t.Fatalf("expected ErrLibraryClosed for nil Recordings, got %v", err)
	}
	if _, err := nilLib.Recording("id"); !errors.Is(err, recordinglibrary.ErrLibraryClosed) {
		t.Fatalf("expected ErrLibraryClosed for nil Recording, got %v", err)
	}

	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	recs, err := lib.Recordings()
	if err != nil {
		t.Fatalf("Recordings failed: %v", err)
	}
	if recs == nil || len(recs) != 0 {
		t.Fatalf("expected non-nil empty Recordings slice, got %#v", recs)
	}
	if _, err := lib.Recording("missing"); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for missing ID, got %v", err)
	}
	if err := lib.Close(); err != nil {
		t.Fatalf("Close failed: %v", err)
	}
	if _, err := lib.Recordings(); !errors.Is(err, recordinglibrary.ErrLibraryClosed) {
		t.Fatalf("expected ErrLibraryClosed after Close, got %v", err)
	}
	if _, err := lib.Recording("missing"); !errors.Is(err, recordinglibrary.ErrLibraryClosed) {
		t.Fatalf("expected ErrLibraryClosed after Close, got %v", err)
	}
}

func TestRecordingsOrderMetadataAndLookup(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	t1 := time.Date(2026, 12, 6, 11, 30, 0, 0, time.UTC)
	t2 := t1.Add(5 * time.Minute)

	sess := publishWithID(t, lib, recordinglibrary.Info{Start: t1, Match: false}, []byte("session-one"))
	m1 := publishWithID(t, lib, recordinglibrary.Info{Start: t2, Match: true, Mode: "Squad FPP", Map: "Erangel"}, []byte("match-one"))
	time.Sleep(2 * time.Millisecond)
	m2 := publishWithID(t, lib, recordinglibrary.Info{Start: t2, Match: true, Mode: "Squad FPP", Map: "Erangel"}, []byte("match-two-longer"))

	recs, err := lib.Recordings()
	if err != nil {
		t.Fatalf("Recordings failed: %v", err)
	}
	if len(recs) != 3 {
		t.Fatalf("expected 3 recordings, got %d (%+v)", len(recs), recs)
	}
	assertRecordingEqual(t, recs[0], m2)
	assertRecordingEqual(t, recs[1], m1)
	assertRecordingEqual(t, recs[2], sess)

	recent, err := lib.Recent()
	if err != nil {
		t.Fatalf("Recent failed: %v", err)
	}
	if len(recent) != 3 || recent[0] != recs[0].Path || recent[1] != recs[1].Path || recent[2] != recs[2].Path {
		t.Fatalf("Recent order %v does not match Recordings %+v", recent, recs)
	}

	for _, want := range []recordinglibrary.Recording{m2, m1, sess} {
		got, err := lib.Recording(want.ID)
		if err != nil {
			t.Fatalf("Recording(%q) failed: %v", want.ID, err)
		}
		assertRecordingEqual(t, got, want)
	}
}

func TestRecordingsExcludesStagedUnownedAndInvalidRecords(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 12, 0, 0, 0, time.UTC)

	stage, err := lib.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if err := os.WriteFile(stage, []byte("staged-mp4"), 0o600); err != nil {
		t.Fatalf("write stage failed: %v", err)
	}
	if err := os.WriteFile(filepath.Join(root, "matches", "unowned.mp4"), []byte("user"), 0o600); err != nil {
		t.Fatalf("write unowned failed: %v", err)
	}
	empty := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(time.Second), Match: false}, nil)
	badRec := `{"id":"bad-state","relPath":"matches/unowned.mp4","start":"2026-12-06T12:00:00Z","createdAt":"2026-12-06T12:00:01Z","match":true,"size":4,"state":"staged"}`
	if err := os.WriteFile(filepath.Join(root, ".kybg", "records", "bad-state.json"), []byte(badRec), 0o600); err != nil {
		t.Fatalf("write bad record failed: %v", err)
	}
	recs, err := lib.Recordings()
	if err != nil {
		t.Fatalf("Recordings failed: %v", err)
	}
	if len(recs) != 0 {
		t.Fatalf("expected no published owned recordings, got %+v", recs)
	}

	invalidIDs := []string{"", " ", " bad", ".", "..", "../escape", "a/b", `a\b`, "a\x00b", recordingIDFromStage(stage), empty.ID, "bad-state", "unowned"}
	for _, id := range invalidIDs {
		if _, err := lib.Recording(id); !errors.Is(err, recordinglibrary.ErrNotOwned) {
			t.Fatalf("Recording(%q) = %v, want ErrNotOwned", id, err)
		}
	}
}

func TestRecordingReconcilesMidPublishOverlap(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 16, 0, 0, 0, time.UTC)
	stage, err := lib.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if err := os.WriteFile(stage, []byte("mid-publish-bytes"), 0o600); err != nil {
		t.Fatalf("write stage failed: %v", err)
	}
	target := filepath.Join(root, "matches", "2026-12-06_16-00-00_vikendi_solo.mp4")
	if err := os.Link(stage, target); err != nil {
		t.Skipf("hardlink unsupported: %v", err)
	}
	stageID := recordingIDFromStage(stage)
	stageRel, _ := filepath.Rel(root, stage)
	recJSON := `{"id":"` + stageID + `","relPath":"matches/2026-12-06_16-00-00_vikendi_solo.mp4","stageRel":"` +
		filepath.ToSlash(stageRel) + `","start":"2026-12-06T16:00:00Z","createdAt":"2026-12-06T16:00:01Z","match":true,"mode":"Solo","map":"Vikendi","size":17,"pinned":false,"state":"publishing"}`
	if err := os.WriteFile(filepath.Join(root, ".kybg", "records", stageID+".json"), []byte(recJSON), 0o600); err != nil {
		t.Fatalf("write record failed: %v", err)
	}
	_ = lib.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	got, err := lib2.Recording(stageID)
	if err != nil {
		t.Fatalf("Recording(%s) failed: %v", stageID, err)
	}
	want := recordinglibrary.Recording{
		ID: stageID, Path: target, Start: ts, Match: true, Mode: "Solo", Map: "Vikendi", Size: 17,
	}
	assertRecordingEqual(t, got, want)
}

func TestRecordingRejectsMissingTamperedAndUnsafe(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 13, 0, 0, 0, time.UTC)

	deleted := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("deleted"))
	tampered := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(time.Minute), Match: true}, []byte("tampered"))
	hardlinked := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(2 * time.Minute), Match: true}, []byte("hardlink"))
	valid := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(3 * time.Minute), Match: false}, []byte("still-valid"))

	if err := os.Remove(deleted.Path); err != nil {
		t.Fatalf("remove failed: %v", err)
	}
	if err := os.WriteFile(tampered.Path, []byte("tampered-modified"), 0o600); err != nil {
		t.Fatalf("tamper write failed: %v", err)
	}
	if err := os.Link(hardlinked.Path, filepath.Join(t.TempDir(), "copy.mp4")); err != nil {
		t.Skipf("hardlink unsupported: %v", err)
	}

	recs, err := lib.Recordings()
	if err != nil {
		t.Fatalf("Recordings failed: %v", err)
	}
	if len(recs) != 1 {
		t.Fatalf("expected only 1 valid recording, got %+v", recs)
	}
	assertRecordingEqual(t, recs[0], valid)

	for _, id := range []string{deleted.ID, tampered.ID, hardlinked.ID} {
		if _, err := lib.Recording(id); !errors.Is(err, recordinglibrary.ErrNotOwned) {
			t.Fatalf("Recording(%q) = %v, want ErrNotOwned", id, err)
		}
	}
}

func TestRecordingRejectsSymlinkedTargetAndDir(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("unix symlink test")
	}
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 14, 0, 0, 0, time.UTC)

	clip := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("sym-target"))
	outside := filepath.Join(t.TempDir(), "outside.mp4")
	if err := os.WriteFile(outside, []byte("sym-target"), 0o600); err != nil {
		t.Fatalf("write outside failed: %v", err)
	}
	if err := os.Remove(clip.Path); err != nil {
		t.Fatalf("remove clip failed: %v", err)
	}
	if err := os.Symlink(outside, clip.Path); err != nil {
		t.Fatalf("symlink clip failed: %v", err)
	}
	if _, err := lib.Recording(clip.ID); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for symlinked clip, got %v", err)
	}

	sess := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(time.Minute), Match: false}, []byte("dir-target"))
	sessionsDir := filepath.Join(root, "sessions")
	if err := os.RemoveAll(sessionsDir); err != nil {
		t.Fatalf("remove sessions dir failed: %v", err)
	}
	if err := os.Symlink(t.TempDir(), sessionsDir); err != nil {
		t.Fatalf("symlink sessions dir failed: %v", err)
	}
	if _, err := lib.Recording(sess.ID); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for symlinked sessions dir, got %v", err)
	}
}

func TestRecordingsPreservesPinAndQuotaBehavior(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 22})
	base := time.Date(2026, 12, 6, 15, 0, 0, 0, time.UTC)

	c1 := publishWithID(t, lib, recordinglibrary.Info{Start: base, Match: true}, []byte("1234567890"))
	c2 := publishWithID(t, lib, recordinglibrary.Info{Start: base.Add(time.Minute), Match: false}, []byte("abcdefghij"))
	c3 := publishWithID(t, lib, recordinglibrary.Info{Start: base.Add(2 * time.Minute), Match: true}, []byte("klmnopqrst"))

	if _, err := lib.Pin(c1.Path); err != nil {
		t.Fatalf("Pin failed: %v", err)
	}
	recs, err := lib.Recordings()
	if err != nil || len(recs) != 3 {
		t.Fatalf("expected 3 recordings before Maintain, got recs=%+v err=%v", recs, err)
	}
	if _, err := lib.Recording(c1.ID); err != nil {
		t.Fatalf("Recording(pinned) failed: %v", err)
	}
	if err := lib.Maintain(); err != nil {
		t.Fatalf("Maintain failed: %v", err)
	}
	assertExists(t, c1.Path)
	assertMissing(t, c2.Path)
	assertExists(t, c3.Path)
	if _, err := lib.Recording(c2.ID); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for evicted clip, got %v", err)
	}
	if _, err := lib.Recording(c1.ID); err != nil {
		t.Fatalf("expected pinned clip to remain owned, got %v", err)
	}
}
