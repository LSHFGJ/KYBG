package recordinglibrary_test

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func assertStoredFrameOrigin(t *testing.T, lib *recordinglibrary.Library, root, id string, want int64) {
	t.Helper()
	got, err := lib.Recording(id)
	if err != nil {
		t.Fatalf("Recording(%s) error = %v", id, err)
	}
	if got.FrameOriginUnixNano != want {
		t.Fatalf("Recording(%s).FrameOriginUnixNano = %d, want %d", id, got.FrameOriginUnixNano, want)
	}
	locked, closer, err := lib.LockRecording(id)
	if err != nil {
		t.Fatalf("LockRecording(%s) error = %v", id, err)
	}
	_ = closer.Close()
	if locked.FrameOriginUnixNano != want {
		t.Fatalf("LockRecording(%s).FrameOriginUnixNano = %d, want %d", id, locked.FrameOriginUnixNano, want)
	}
	raw, err := os.ReadFile(filepath.Join(root, ".kybg", "records", id+".json"))
	if err != nil {
		t.Fatalf("ReadFile(%s) error = %v", id, err)
	}
	if want == 0 && strings.Contains(string(raw), `"frameOriginUnixNano"`) {
		t.Fatalf("expected frameOriginUnixNano omitted from JSON record, got %s", string(raw))
	}
	if want > 0 && !strings.Contains(string(raw), `"frameOriginUnixNano":`+strconv.FormatInt(want, 10)) {
		t.Fatalf("expected frameOriginUnixNano=%d in JSON record, got %s", want, string(raw))
	}
}

func TestPublishFrameOriginRoundTripAndOmitEmpty(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 8, 15, 0, 0, time.UTC)
	matchOrigin := ts.Add(1250 * time.Millisecond).UnixNano()
	sessionOrigin := ts.Add(2*time.Minute + 750*time.Millisecond).UnixNano()

	matchRec := publishWithID(t, lib, recordinglibrary.Info{
		Start: ts, FrameOriginUnixNano: matchOrigin, Match: true,
		MatchID: "4ad97f85-cf9b-11e7-b84e-0a586460f001", Mode: "squad", Map: "Erangel",
	}, []byte("match-with-origin"))
	zeroRec := publishWithID(t, lib, recordinglibrary.Info{
		Start: ts.Add(time.Minute), Match: true, Mode: "solo", Map: "Miramar",
	}, []byte("match-zero-origin"))
	negRec := publishWithID(t, lib, recordinglibrary.Info{
		Start: ts.Add(90 * time.Second), FrameOriginUnixNano: -500, Match: true,
	}, []byte("match-negative-origin"))
	sessRec := publishWithID(t, lib, recordinglibrary.Info{
		Start: ts.Add(2 * time.Minute), FrameOriginUnixNano: sessionOrigin, Match: false,
	}, []byte("session-with-origin"))

	assertStoredFrameOrigin(t, lib, root, matchRec.ID, matchOrigin)
	assertStoredFrameOrigin(t, lib, root, zeroRec.ID, 0)
	assertStoredFrameOrigin(t, lib, root, negRec.ID, 0)
	assertStoredFrameOrigin(t, lib, root, sessRec.ID, sessionOrigin)

	recs, err := lib.Recordings()
	if err != nil {
		t.Fatalf("Recordings() error = %v", err)
	}
	wantOrigins := []int64{sessionOrigin, 0, 0, matchOrigin}
	if len(recs) != len(wantOrigins) {
		t.Fatalf("len(Recordings()) = %d, want %d", len(recs), len(wantOrigins))
	}
	for i, want := range wantOrigins {
		if recs[i].FrameOriginUnixNano != want {
			t.Fatalf("recs[%d].FrameOriginUnixNano = %d, want %d", i, recs[i].FrameOriginUnixNano, want)
		}
	}
}

func patchRecordField(t *testing.T, root, id, key, rawValue string) {
	t.Helper()
	recPath := filepath.Join(root, ".kybg", "records", id+".json")
	raw, err := os.ReadFile(recPath)
	if err != nil {
		t.Fatalf("ReadFile(%s) error = %v", recPath, err)
	}
	var obj map[string]json.RawMessage
	if err := json.Unmarshal(raw, &obj); err != nil {
		t.Fatalf("Unmarshal(%s) error = %v", recPath, err)
	}
	obj[key] = json.RawMessage(rawValue)
	patched, err := json.Marshal(obj)
	if err != nil {
		t.Fatalf("Marshal patched error = %v", err)
	}
	if err := os.WriteFile(recPath, patched, 0o600); err != nil {
		t.Fatalf("WriteFile patched error = %v", err)
	}
}

func assertNegativeOnDiskClamped(t *testing.T, lib *recordinglibrary.Library, id string, wantReview []byte) {
	t.Helper()
	got, err := lib.Recording(id)
	if err != nil {
		t.Fatalf("Recording(negative on disk) error = %v", err)
	}
	if got.FrameOriginUnixNano != 0 {
		t.Fatalf("Recording(negative on disk).FrameOriginUnixNano = %d, want 0", got.FrameOriginUnixNano)
	}
	locked, closer, err := lib.LockRecording(id)
	if err != nil {
		t.Fatalf("LockRecording(negative on disk) error = %v", err)
	}
	_ = closer.Close()
	if locked.FrameOriginUnixNano != 0 {
		t.Fatalf("LockRecording(negative on disk).FrameOriginUnixNano = %d, want 0", locked.FrameOriginUnixNano)
	}
	loadedReview, err := lib.LoadReview(id)
	if err != nil || string(loadedReview) != string(wantReview) {
		t.Fatalf("LoadReview(legacy) = %q, %v; want %q", string(loadedReview), err, string(wantReview))
	}
}

func TestLegacyAndInvalidRecordFrameOriginDefaultsToZero(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 10, 0, 0, 0, time.UTC)

	legacy := publishWithID(t, lib, recordinglibrary.Info{
		Start: ts, Match: true, Mode: "duo", Map: "Sanhok",
	}, []byte("legacy-bytes"))

	assertStoredFrameOrigin(t, lib, root, legacy.ID, 0)
	reviewJSON := []byte(`{"version":1,"notes":"legacy"}`)
	if err := lib.SaveReview(legacy.ID, recordinglibrary.ReviewUpdate{After: reviewJSON}); err != nil {
		t.Fatalf("SaveReview(legacy) error = %v", err)
	}
	if _, err := lib.Pin(legacy.Path); err != nil {
		t.Fatalf("Pin(legacy) error = %v", err)
	}
	assertStoredFrameOrigin(t, lib, root, legacy.ID, 0)

	patchRecordField(t, root, legacy.ID, "frameOriginUnixNano", "-123456")
	assertNegativeOnDiskClamped(t, lib, legacy.ID, reviewJSON)
}

func TestPinAndReviewPreserveFrameOrigin(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 12, 0, 0, 0, time.UTC)
	origin := ts.Add(350 * time.Millisecond).UnixNano()
	const matchUUID = "5ad97f85-cf9b-11e7-b84e-0a586460f002"

	rec := publishWithID(t, lib, recordinglibrary.Info{
		Start:               ts,
		FrameOriginUnixNano: origin,
		Match:               true,
		MatchID:             matchUUID,
		Mode:                "squad",
		Map:                 "Erangel",
	}, []byte("match-data"))
	reviewJSON := []byte(`{"version":1,"matchId":"` + matchUUID + `"}`)
	if err := lib.SaveReview(rec.ID, recordinglibrary.ReviewUpdate{After: reviewJSON}); err != nil {
		t.Fatalf("SaveReview() error = %v", err)
	}
	assertStoredFrameOrigin(t, lib, root, rec.ID, origin)

	if _, err := lib.Pin(rec.Path); err != nil {
		t.Fatalf("Pin() error = %v", err)
	}
	assertStoredFrameOrigin(t, lib, root, rec.ID, origin)
	if loaded, err := lib.LoadReview(rec.ID); err != nil || string(loaded) != string(reviewJSON) {
		t.Fatalf("LoadReview() after Pin = %q, %v; want %q", string(loaded), err, string(reviewJSON))
	}

	if _, err := lib.Unpin(rec.Path); err != nil {
		t.Fatalf("Unpin() error = %v", err)
	}
	assertStoredFrameOrigin(t, lib, root, rec.ID, origin)
}

func stageMidPublishOverlapWithOrigin(t *testing.T, lib *recordinglibrary.Library, root string, ts time.Time, targetName string, origin int64) string {
	t.Helper()
	stage, err := lib.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate() failed: %v", err)
	}
	if err := os.WriteFile(stage, []byte("mid-publish-bytes"), 0o600); err != nil {
		t.Fatalf("write stage failed: %v", err)
	}
	target := filepath.Join(root, "matches", targetName)
	if err := os.Link(stage, target); err != nil {
		t.Skipf("hardlink unsupported: %v", err)
	}
	stageID := recordingIDFromStage(stage)
	stageRel, _ := filepath.Rel(root, stage)
	recJSON := `{"id":"` + stageID + `","relPath":"matches/` + targetName + `","stageRel":"` +
		filepath.ToSlash(stageRel) + `","start":"` + ts.UTC().Format(time.RFC3339) +
		`","createdAt":"` + ts.Add(time.Second).UTC().Format(time.RFC3339) +
		`","frameOriginUnixNano":` + strconv.FormatInt(origin, 10) +
		`,"match":true,"mode":"Solo","map":"Vikendi","size":17,"pinned":false,"state":"publishing"}`
	if err := os.WriteFile(filepath.Join(root, ".kybg", "records", stageID+".json"), []byte(recJSON), 0o600); err != nil {
		t.Fatalf("write record failed: %v", err)
	}
	return stageID
}

func TestRecoveryPreservesFrameOriginAndDefaultsUnknownStageToZero(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 16, 0, 0, 0, time.UTC)
	origin := ts.Add(500 * time.Millisecond).UnixNano()

	stageIDPositive := stageMidPublishOverlapWithOrigin(t, lib1, root, ts, "2026-12-06_16-00-00_vikendi_solo.mp4", origin)
	stageIDNegative := stageMidPublishOverlapWithOrigin(t, lib1, root, ts.Add(30*time.Second), "2026-12-06_16-00-30_vikendi_solo.mp4", -42)

	stageNoMeta, err := lib1.Allocate(ts.Add(time.Minute))
	if err != nil {
		t.Fatalf("Allocate(no-meta) failed: %v", err)
	}
	if err := os.WriteFile(stageNoMeta, []byte("recovered-old-stage"), 0o600); err != nil {
		t.Fatalf("write stageNoMeta failed: %v", err)
	}
	stageIDNoMeta := recordingIDFromStage(stageNoMeta)
	_ = lib1.Close()

	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	assertStoredFrameOrigin(t, lib2, root, stageIDPositive, origin)
	assertStoredFrameOrigin(t, lib2, root, stageIDNegative, 0)
	assertStoredFrameOrigin(t, lib2, root, stageIDNoMeta, 0)
	gotRecovered, err := lib2.Recording(stageIDNoMeta)
	if err != nil {
		t.Fatalf("Recording(%s) failed: %v", stageIDNoMeta, err)
	}
	if gotRecovered.Match || gotRecovered.FrameOriginUnixNano != 0 {
		t.Fatalf("recovered old stage = %+v, want Match=false and FrameOriginUnixNano=0", gotRecovered)
	}
}
