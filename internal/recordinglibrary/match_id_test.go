package recordinglibrary_test

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func assertStoredMatchID(t *testing.T, lib *recordinglibrary.Library, root, id, wantMatchID string) {
	t.Helper()
	got, err := lib.Recording(id)
	if err != nil {
		t.Fatalf("Recording(%s) error = %v", id, err)
	}
	if got.MatchID != wantMatchID {
		t.Fatalf("Recording(%s).MatchID = %q, want %q", id, got.MatchID, wantMatchID)
	}
	raw, err := os.ReadFile(filepath.Join(root, ".kybg", "records", id+".json"))
	if err != nil {
		t.Fatalf("ReadFile(%s) error = %v", id, err)
	}
	if wantMatchID == "" && strings.Contains(string(raw), `"matchId"`) {
		t.Fatalf("expected matchId omitted from JSON record, got %s", string(raw))
	}
	if wantMatchID != "" && !strings.Contains(string(raw), `"matchId":"`+wantMatchID+`"`) {
		t.Fatalf("expected matchId in JSON record, got %s", string(raw))
	}
}

func TestPublishMatchIDRoundTripAndOmitEmpty(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 8, 15, 0, 0, time.UTC)
	const matchUUID = "1ad97f85-cf9b-11e7-b84e-0a586460f004"

	withID := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true, MatchID: matchUUID, Mode: "squad", Map: "Erangel"}, []byte("with-match-id"))
	withoutID := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(time.Minute), Match: true, Mode: "solo", Map: "Miramar"}, []byte("without-match-id"))
	session := publishWithID(t, lib, recordinglibrary.Info{Start: ts.Add(2 * time.Minute), Match: false, MatchID: matchUUID}, []byte("session-ignored-id"))

	assertStoredMatchID(t, lib, root, withID.ID, matchUUID)
	assertStoredMatchID(t, lib, root, withoutID.ID, "")
	assertStoredMatchID(t, lib, root, session.ID, "")

	recs, err := lib.Recordings()
	if err != nil {
		t.Fatalf("Recordings() error = %v", err)
	}
	if len(recs) != 3 || recs[0].MatchID != "" || recs[1].MatchID != "" || recs[2].MatchID != matchUUID {
		t.Fatalf("unexpected Recordings MatchIDs: %+v", recs)
	}
}

func TestPinAndReviewPreserveMatchID(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 9, 0, 0, 0, time.UTC)
	const matchUUID = "2ad97f85-cf9b-11e7-b84e-0a586460f005"

	rec := publishWithID(t, lib, recordinglibrary.Info{Start: ts, Match: true, MatchID: matchUUID, Mode: "squad", Map: "Erangel"}, []byte("match-data"))
	reviewJSON := []byte(`{"version":1,"matchId":"` + matchUUID + `"}`)
	if err := lib.SaveReview(rec.ID, recordinglibrary.ReviewUpdate{After: reviewJSON}); err != nil {
		t.Fatalf("SaveReview() error = %v", err)
	}
	assertStoredMatchID(t, lib, root, rec.ID, matchUUID)

	if _, err := lib.Pin(rec.Path); err != nil {
		t.Fatalf("Pin() error = %v", err)
	}
	assertStoredMatchID(t, lib, root, rec.ID, matchUUID)
	if loaded, err := lib.LoadReview(rec.ID); err != nil || string(loaded) != string(reviewJSON) {
		t.Fatalf("LoadReview() after Pin = %q, %v; want %q", string(loaded), err, string(reviewJSON))
	}

	if _, err := lib.Unpin(rec.Path); err != nil {
		t.Fatalf("Unpin() error = %v", err)
	}
	assertStoredMatchID(t, lib, root, rec.ID, matchUUID)
}

func stageMidPublishOverlap(t *testing.T, lib *recordinglibrary.Library, root string, ts time.Time, matchUUID string) string {
	t.Helper()
	stage, err := lib.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate() failed: %v", err)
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
		filepath.ToSlash(stageRel) + `","start":"2026-12-06T16:00:00Z","createdAt":"2026-12-06T16:00:01Z","match":true,"matchId":"` +
		matchUUID + `","mode":"Solo","map":"Vikendi","size":17,"pinned":false,"state":"publishing"}`
	if err := os.WriteFile(filepath.Join(root, ".kybg", "records", stageID+".json"), []byte(recJSON), 0o600); err != nil {
		t.Fatalf("write record failed: %v", err)
	}
	return stageID
}

func TestMidPublishOverlapPreservesMatchIDAndRecoveredStageStaysUnknown(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 16, 0, 0, 0, time.UTC)
	const matchUUID = "3ad97f85-cf9b-11e7-b84e-0a586460f006"

	stageID1 := stageMidPublishOverlap(t, lib1, root, ts, matchUUID)
	stage2, err := lib1.Allocate(ts.Add(time.Minute))
	if err != nil {
		t.Fatalf("Allocate(2) failed: %v", err)
	}
	if err := os.WriteFile(stage2, []byte("recovered-old-stage"), 0o600); err != nil {
		t.Fatalf("write stage2 failed: %v", err)
	}
	stageID2 := recordingIDFromStage(stage2)
	_ = lib1.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	assertStoredMatchID(t, lib2, root, stageID1, matchUUID)
	gotRecovered, err := lib2.Recording(stageID2)
	if err != nil {
		t.Fatalf("Recording(%s) failed: %v", stageID2, err)
	}
	if gotRecovered.Match || gotRecovered.MatchID != "" {
		t.Fatalf("recovered old stage = %+v, want Match=false and empty MatchID", gotRecovered)
	}
}
