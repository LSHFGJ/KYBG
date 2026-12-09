package matchreview

import (
	"context"
	"encoding/json"
	"errors"
	"path/filepath"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestManualImportRejectsDetectedMatchBeforeReadingSource(t *testing.T) {
	svc, recording := publishSyntheticRecording(t, detectedInfo(), 45*time.Second)
	if CanImportManually(recording) {
		t.Fatal("a detected Steam match should not allow manual import")
	}
	missing := filepath.Join(t.TempDir(), "absent-telemetry.json")
	for _, tc := range []struct {
		name   string
		source ImportSource
	}{
		{name: "local_file", source: ImportSource{Path: missing, Player: "Tester"}},
		{name: "steam_match", source: ImportSource{MatchID: testMatchUUID, Player: "Tester"}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), time.Second)
			defer cancel()
			if _, err := svc.ImportManual(ctx, recording.ID, tc.source); !errors.Is(err, ErrDetectedMatch) {
				t.Fatalf("ImportManual() error = %v, want ErrDetectedMatch", err)
			}
		})
	}
}

func TestCanImportManuallyRequiresDetectedSteamMatch(t *testing.T) {
	replayKey := "match.bro.airoyale.pc-2018-44.steam.squad.as.2026.06.02.10." + testMatchUUID
	for _, tc := range []struct {
		name string
		rec  recordinglibrary.Recording
		want bool
	}{
		{name: "missing_match_id", rec: recordinglibrary.Recording{Match: true}, want: true},
		{name: "unknown_match_id", rec: recordinglibrary.Recording{Match: true, MatchID: "local"}, want: true},
		{name: "session_with_match_id", rec: recordinglibrary.Recording{Match: false, MatchID: testMatchUUID}, want: true},
		{name: "canonical_uuid", rec: recordinglibrary.Recording{Match: true, MatchID: testMatchUUID}, want: false},
		{name: "replay_key", rec: recordinglibrary.Recording{Match: true, MatchID: replayKey}, want: false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := CanImportManually(tc.rec); got != tc.want {
				t.Fatalf("CanImportManually() = %v, want %v", got, tc.want)
			}
		})
	}
}

func TestManualImportAllowsRecordingWithoutDetectedMatch(t *testing.T) {
	info := recordinglibrary.Info{Start: time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC), Match: true, Map: "Baltic_Main"}
	svc, recording := publishSyntheticRecording(t, info, 45*time.Second)
	if !CanImportManually(recording) {
		t.Fatal("a match recording without a Steam UUID should allow manual import")
	}
	review, err := svc.ImportManual(context.Background(), recording.ID, writeTelemetryFile(t, testTelemetryID))
	if err != nil || review.MatchID != testMatchUUID {
		t.Fatalf("ImportManual() = %+v, %v", review, err)
	}
	if review.Automatic {
		t.Fatalf("manual import without a frame origin was automatic: %+v", review)
	}
}

func TestDetectedImportKeepsSavedAlignmentWithoutNetwork(t *testing.T) {
	svc, recording := publishSyntheticRecording(t, detectedInfo(), 45*time.Second)
	if _, err := svc.Import(context.Background(), recording.ID, writeTelemetryFile(t, testTelemetryID)); err != nil {
		t.Fatalf("legacy Import() error = %v", err)
	}
	anchors := [2]Anchor{
		{EventID: "1", Position: 20 * time.Second},
		{EventID: "2", Position: 30 * time.Second},
	}
	if _, err := svc.Align(recording.ID, anchors); err != nil {
		t.Fatalf("Align() error = %v", err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	review, err := svc.ImportDetected(ctx, recording.ID, "Missing")
	if err != nil {
		t.Fatalf("ImportDetected() error = %v", err)
	}
	if review.Player != "Tester" || len(review.Anchors) != 2 {
		t.Fatalf("saved review was replaced: %+v", review)
	}
	if review.Anchors[0] != anchors[0] || review.Anchors[1] != anchors[1] {
		t.Fatalf("anchors = %+v, want %+v", review.Anchors, anchors)
	}
}

func TestDetectedImportUsesPersistedUUIDAndPlayer(t *testing.T) {
	info := detectedInfo()
	info.MatchID = testUpperUUID
	svc, recording := publishSyntheticRecording(t, info, 45*time.Second)
	var captured ImportSource
	stubPrepareImport(t, func(_ context.Context, _ recordinglibrary.Recording, source ImportSource) (savedReview, error) {
		captured = source
		return policySavedReview("Tester", source.MatchID), nil
	})
	review, err := svc.ImportDetected(context.Background(), recording.ID, "Tester")
	if err != nil {
		t.Fatalf("ImportDetected() error = %v", err)
	}
	if captured.Path != "" || captured.MatchID != testMatchUUID || captured.Player != "Tester" {
		t.Fatalf("detected source = %+v, want only the normalized UUID and player", captured)
	}
	if review.MatchID != testMatchUUID || review.Player != "Tester" || review.Duration != 45*time.Second {
		t.Fatalf("ImportDetected() = %+v", review)
	}
}

func TestDetectedImportKeepsConcurrentReview(t *testing.T) {
	svc, recording := publishSyntheticRecording(t, detectedInfo(), 45*time.Second)
	stubPrepareImport(t, func(_ context.Context, _ recordinglibrary.Recording, _ ImportSource) (savedReview, error) {
		if err := writeConcurrentReview(svc.root, recording.ID, policySavedReview("Concurrent", testMatchUUID)); err != nil {
			return savedReview{}, err
		}
		return policySavedReview("Automatic", testMatchUUID), nil
	})
	if _, err := svc.ImportDetected(context.Background(), recording.ID, "Tester"); !errors.Is(err, recordinglibrary.ErrReviewChanged) {
		t.Fatalf("ImportDetected() error = %v, want ErrReviewChanged", err)
	}
	saved, err := svc.Load(recording.ID)
	if err != nil || saved.Player != "Concurrent" {
		t.Fatalf("concurrent review was replaced: %+v, %v", saved, err)
	}
}

func detectedInfo() recordinglibrary.Info {
	return recordinglibrary.Info{
		Start:   time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC),
		Match:   true,
		MatchID: testMatchUUID,
		Map:     "Baltic_Main",
	}
}

func policySavedReview(player, matchID string) savedReview {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	return savedReview{
		Version:  currentVersion,
		MatchID:  matchID,
		Player:   player,
		Start:    start,
		Duration: 45 * time.Second,
		Events:   []savedEvent{{ID: "start", Label: "Start", At: start}},
	}
}

func writeConcurrentReview(root, id string, review savedReview) error {
	data, err := json.Marshal(review)
	if err != nil {
		return err
	}
	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: root})
	if err != nil {
		return err
	}
	defer func() { _ = lib.Close() }()
	return lib.SaveReview(id, recordinglibrary.ReviewUpdate{After: data})
}

func stubPrepareImport(t *testing.T, stub func(context.Context, recordinglibrary.Recording, ImportSource) (savedReview, error)) {
	t.Helper()
	original := prepareImport
	prepareImport = stub
	t.Cleanup(func() { prepareImport = original })
}
