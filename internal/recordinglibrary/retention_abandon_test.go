package recordinglibrary_test

import (
	"bytes"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func partialPathForStage(stage string) string {
	return strings.TrimSuffix(stage, ".mp4") + ".partial"
}

func createNewFile(t *testing.T, path string, data []byte) {
	t.Helper()
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		t.Fatalf("create_new %s failed: %v", path, err)
	}
	if _, err := f.Write(data); err != nil {
		_ = f.Close()
		t.Fatalf("write %s failed: %v", path, err)
	}
	if err := f.Close(); err != nil {
		t.Fatalf("close %s failed: %v", path, err)
	}
}

func TestAbandonLifecycleAndGuards(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	now := time.Date(2026, 12, 6, 18, 0, 0, 0, time.UTC)

	stageEmpty, err := lib1.Allocate(now)
	if err != nil {
		t.Fatalf("Allocate empty failed: %v", err)
	}
	if err := lib2.Abandon(stageEmpty); !errors.Is(err, recordinglibrary.ErrActiveStage) {
		t.Fatalf("expected ErrActiveStage abandoning another instance's lease, got %v", err)
	}
	if err := lib1.Abandon(stageEmpty); err != nil {
		t.Fatalf("Abandon empty failed: %v", err)
	}
	if err := lib1.Abandon(stageEmpty); err != nil {
		t.Fatalf("idempotent Abandon failed: %v", err)
	}

	stagePartial, err := lib1.Allocate(now.Add(time.Second))
	if err != nil {
		t.Fatalf("Allocate partial failed: %v", err)
	}
	partial := partialPathForStage(stagePartial)
	createNewFile(t, partial, []byte("aborted-partial"))
	if err := lib1.Abandon(stagePartial); err != nil {
		t.Fatalf("Abandon partial failed: %v", err)
	}
	assertMissing(t, partial)
	assertMissing(t, stagePartial)

	pub := publishBytes(t, lib1, recordinglibrary.Info{Start: now, Match: true}, []byte("keep-published"))
	if err := lib1.Abandon(pub); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned abandoning published clip, got %v", err)
	}
	assertExists(t, pub)
}

func TestMaintainKeepingProtectsWithoutMutatingPin(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 100})
	base := time.Date(2026, 12, 6, 18, 10, 0, 0, time.UTC)

	oldSession := publishBytes(t, lib, recordinglibrary.Info{Start: base, Match: false}, bytes.Repeat([]byte("s"), 30))
	justMatch := publishBytes(t, lib, recordinglibrary.Info{Start: base.Add(time.Minute), Match: true, Map: "Erangel"}, bytes.Repeat([]byte("m"), 40))

	stage, err := lib.Allocate(base.Add(2 * time.Minute))
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	partial := partialPathForStage(stage)
	createNewFile(t, partial, bytes.Repeat([]byte("p"), 80))

	if err := lib.MaintainKeeping(justMatch); !errors.Is(err, recordinglibrary.ErrNoSpace) {
		t.Fatalf("expected ErrNoSpace when active .partial + kept match exceed MaxBytes, got %v", err)
	}
	assertMissing(t, oldSession)
	assertExists(t, justMatch)
	assertExists(t, partial)

	// MaintainKeeping must not mutate user pin: plain Maintain can still evict justMatch.
	if err := lib.Maintain(); err != nil {
		t.Fatalf("plain Maintain failed: %v", err)
	}
	assertMissing(t, justMatch)
	assertExists(t, partial)
}

func TestMaintainKeepingRejectsUnowned(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	if err := lib.MaintainKeeping(""); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for empty path, got %v", err)
	}
	unknown := filepath.Join(root, "matches", "unknown.mp4")
	createNewFile(t, unknown, []byte("unknown"))
	if err := lib.MaintainKeeping(unknown); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for unowned file, got %v", err)
	}
	assertExists(t, unknown)
}

func TestUnknownStageFilesIgnoredAndInactivePartialReclaimed(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 50})
	stageDir := filepath.Join(root, ".kybg", "stage")
	unknownTmp := filepath.Join(stageDir, ".tmp-foreign")
	unknownPartial := filepath.Join(stageDir, "foreign.partial")
	createNewFile(t, unknownTmp, bytes.Repeat([]byte("u"), 90))
	createNewFile(t, unknownPartial, bytes.Repeat([]byte("u"), 90))

	owned := publishBytes(t, lib1, recordinglibrary.Info{Start: time.Date(2026, 12, 6, 18, 20, 0, 0, time.UTC), Match: true}, bytes.Repeat([]byte("o"), 40))
	if err := lib1.Maintain(); err != nil {
		t.Fatalf("unknown stage files must not count against MaxBytes: %v", err)
	}
	assertExists(t, owned)
	assertExists(t, unknownTmp)
	assertExists(t, unknownPartial)

	abandonedStage, err := lib1.Allocate(time.Date(2026, 12, 6, 18, 21, 0, 0, time.UTC))
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	abandonedPartial := partialPathForStage(abandonedStage)
	createNewFile(t, abandonedPartial, []byte("crashed-partial"))
	_ = lib1.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 50})
	if err := lib2.Maintain(); err != nil {
		t.Fatalf("Maintain failed: %v", err)
	}
	assertMissing(t, abandonedPartial)
	assertExists(t, unknownTmp)
	assertExists(t, unknownPartial)
}

func TestImmutableIdentityAndInPlaceModificationFailClosed(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 5})
	ts := time.Date(2026, 12, 6, 18, 30, 0, 0, time.UTC)

	pubSize := publishBytes(t, lib, recordinglibrary.Info{Start: ts, Match: true, Map: "Taego"}, []byte("original-17-bytes"))
	if err := os.WriteFile(pubSize, []byte("mutated-in-place-longer"), 0o600); err != nil {
		t.Fatalf("in-place write failed: %v", err)
	}
	pubMtime := publishBytes(t, lib, recordinglibrary.Info{Start: ts.Add(time.Minute), Match: true, Map: "Rondo"}, []byte("same-length-data!"))
	newTime := time.Date(2025, 1, 1, 0, 0, 0, 0, time.UTC)
	if err := os.Chtimes(pubMtime, newTime, newTime); err != nil {
		t.Fatalf("chtimes failed: %v", err)
	}

	if err := lib.Maintain(); err != nil {
		t.Fatalf("Maintain failed: %v", err)
	}
	assertFileContent(t, pubSize, "mutated-in-place-longer")
	assertFileContent(t, pubMtime, "same-length-data!")
	if _, err := lib.Pin(pubSize); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned after size change, got %v", err)
	}
	if _, err := lib.Pin(pubMtime); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned after mtime change, got %v", err)
	}
	recent, err := lib.Recent()
	if err != nil || len(recent) != 0 {
		t.Fatalf("expected changed files not re-adopted in Recent, got recent=%v err=%v", recent, err)
	}
}
