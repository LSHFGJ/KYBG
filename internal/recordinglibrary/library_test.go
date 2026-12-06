package recordinglibrary_test

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func openTestLibrary(t *testing.T, opts recordinglibrary.Options) *recordinglibrary.Library {
	t.Helper()
	lib, err := recordinglibrary.Open(opts)
	if err != nil {
		t.Fatalf("Open failed: %v", err)
	}
	t.Cleanup(func() { _ = lib.Close() })
	return lib
}

func publishBytes(t *testing.T, lib *recordinglibrary.Library, info recordinglibrary.Info, payload []byte) string {
	t.Helper()
	stage, err := lib.Allocate(info.Start)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if _, err := os.Stat(stage); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected non-existing stage path, got stat err=%v", err)
	}
	if err := os.WriteFile(stage, payload, 0o600); err != nil {
		t.Fatalf("write stage failed: %v", err)
	}
	out, err := lib.Publish(stage, info)
	if err != nil {
		t.Fatalf("Publish failed: %v", err)
	}
	return out
}

func TestOpenValidation(t *testing.T) {
	if _, err := recordinglibrary.Open(recordinglibrary.Options{}); !errors.Is(err, recordinglibrary.ErrInvalidOptions) {
		t.Fatalf("expected ErrInvalidOptions, got %v", err)
	}
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	recent, err := lib.Recent()
	if err != nil {
		t.Fatalf("Recent failed: %v", err)
	}
	if len(recent) != 0 {
		t.Fatalf("expected empty recent list, got %v", recent)
	}
}

func TestPublishMatchSessionNoOverwriteAndRecent(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	t1 := time.Date(2026, 12, 6, 11, 30, 0, 0, time.UTC)
	t2 := t1.Add(5 * time.Minute)

	matchInfo := recordinglibrary.Info{Start: t2, Match: true, Mode: "Squad FPP", Map: "Erangel"}
	match1 := publishBytes(t, lib, matchInfo, []byte("match-one"))
	match2 := publishBytes(t, lib, matchInfo, []byte("match-two"))
	sess1 := publishBytes(t, lib, recordinglibrary.Info{Start: t1, Match: false}, []byte("session-one"))

	if !strings.Contains(match1, string(filepath.Separator)+"matches"+string(filepath.Separator)) {
		t.Fatalf("expected match path under matches/, got %s", match1)
	}
	if !strings.Contains(sess1, string(filepath.Separator)+"sessions"+string(filepath.Separator)) {
		t.Fatalf("expected session path under sessions/, got %s", sess1)
	}
	if match1 == match2 {
		t.Fatalf("expected distinct no-overwrite paths, both got %s", match1)
	}
	assertFileContent(t, match1, "match-one")
	assertFileContent(t, match2, "match-two")

	recent, err := lib.Recent()
	if err != nil {
		t.Fatalf("Recent failed: %v", err)
	}
	if len(recent) != 3 || recent[0] != match2 || recent[1] != match1 || recent[2] != sess1 {
		t.Fatalf("unexpected Recent order: %v", recent)
	}
}

func TestPublishDoesNotOverwriteUnknownFile(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 12, 0, 0, 0, time.UTC)

	userFile := filepath.Join(root, "matches", "2026-12-06_12-00-00_miramar_duo.mp4")
	if err := os.WriteFile(userFile, []byte("user-video"), 0o600); err != nil {
		t.Fatalf("write user file failed: %v", err)
	}
	published := publishBytes(t, lib, recordinglibrary.Info{Start: ts, Match: true, Map: "Miramar", Mode: "Duo"}, []byte("owned-video"))
	if published == userFile {
		t.Fatalf("Publish collided with user file %s", userFile)
	}
	assertFileContent(t, userFile, "user-video")
	assertFileContent(t, published, "owned-video")
}

func TestMaintainEvictsOldestUnpinnedAndPreservesPinnedAndUnknown(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 25})
	base := time.Date(2026, 12, 6, 10, 0, 0, 0, time.UTC)

	p1 := publishBytes(t, lib, recordinglibrary.Info{Start: base, Match: true}, []byte("1234567890"))
	p2 := publishBytes(t, lib, recordinglibrary.Info{Start: base.Add(time.Minute)}, []byte("abcdefghij"))
	p3 := publishBytes(t, lib, recordinglibrary.Info{Start: base.Add(2 * time.Minute)}, []byte("klmnopqrst"))
	userFile := filepath.Join(root, "personal.mp4")
	if err := os.WriteFile(userFile, []byte("keep-user-file-forever"), 0o600); err != nil {
		t.Fatalf("write user file failed: %v", err)
	}

	pinned, err := lib.Pin(p1)
	if err != nil {
		t.Fatalf("Pin failed: %v", err)
	}
	if pinned != p1 {
		t.Fatalf("expected stable pin path %s, got %s", p1, pinned)
	}
	if err := lib.Maintain(); err != nil {
		t.Fatalf("Maintain failed: %v", err)
	}
	assertExists(t, p1)
	assertMissing(t, p2)
	assertExists(t, p3)
	assertFileContent(t, userFile, "keep-user-file-forever")
}

func TestMaintainSignalsNoSpaceWhenQuotaImpossible(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 5})
	ts := time.Date(2026, 12, 6, 10, 0, 0, 0, time.UTC)

	p1 := publishBytes(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("pinned-ten"))
	if _, err := lib.Pin(p1); err != nil {
		t.Fatalf("Pin failed: %v", err)
	}
	if err := lib.Maintain(); !errors.Is(err, recordinglibrary.ErrNoSpace) {
		t.Fatalf("expected ErrNoSpace when pinned exceeds MaxBytes, got %v", err)
	}
	assertExists(t, p1)

	libReserve := openTestLibrary(t, recordinglibrary.Options{Root: root, ReserveBytes: ^uint64(0)})
	if err := libReserve.Maintain(); !errors.Is(err, recordinglibrary.ErrNoSpace) {
		t.Fatalf("expected ErrNoSpace for impossible ReserveBytes, got %v", err)
	}
}

func TestHardlinkedPublishedNotEvicted(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 5})
	ts := time.Date(2026, 12, 6, 10, 30, 0, 0, time.UTC)

	pub := publishBytes(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("published-data"))
	external := filepath.Join(t.TempDir(), "hardlink-copy.mp4")
	if err := os.Link(pub, external); err != nil {
		t.Skipf("hardlink unsupported: %v", err)
	}
	if _, err := lib.Pin(pub); !errors.Is(err, recordinglibrary.ErrUnsafePath) {
		t.Fatalf("expected ErrUnsafePath pinning hardlinked file, got %v", err)
	}
	if err := lib.Maintain(); err != nil {
		t.Fatalf("Maintain failed: %v", err)
	}
	assertExists(t, pub)
	assertFileContent(t, external, "published-data")
}

func TestMidPublishLinkOverlapRecovery(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 16, 0, 0, 0, time.UTC)
	stage, err := lib1.Allocate(ts)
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
	stageID := strings.TrimSuffix(filepath.Base(stage), ".mp4")
	stageRel, _ := filepath.Rel(root, stage)
	recJSON := `{"id":"` + stageID + `","relPath":"matches/2026-12-06_16-00-00_vikendi_solo.mp4","stageRel":"` +
		filepath.ToSlash(stageRel) + `","start":"2026-12-06T16:00:00Z","createdAt":"2026-12-06T16:00:01Z","match":true,"mode":"Solo","map":"Vikendi","size":17,"pinned":false,"state":"publishing"}`
	if err := os.WriteFile(filepath.Join(root, ".kybg", "records", stageID+".json"), []byte(recJSON), 0o600); err != nil {
		t.Fatalf("write record failed: %v", err)
	}
	_ = lib1.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	recent, err := lib2.Recent()
	if err != nil {
		t.Fatalf("Recent failed: %v", err)
	}
	if len(recent) != 1 || recent[0] != target {
		t.Fatalf("expected recovered target %s, got %v", target, recent)
	}
	assertMissing(t, stage)
	assertFileContent(t, target, "mid-publish-bytes")
}

func assertFileContent(t *testing.T, path, want string) {
	t.Helper()
	got, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("ReadFile(%s) failed: %v", path, err)
	}
	if string(got) != want {
		t.Fatalf("file %s = %q, want %q", path, string(got), want)
	}
}

func assertExists(t *testing.T, path string) {
	t.Helper()
	if _, err := os.Stat(path); err != nil {
		t.Fatalf("expected %s to exist: %v", path, err)
	}
}

func assertMissing(t *testing.T, path string) {
	t.Helper()
	if _, err := os.Stat(path); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected %s to be removed, got err=%v", path, err)
	}
}
