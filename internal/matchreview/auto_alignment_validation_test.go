package matchreview

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestAutoAlignmentImplausibleClocks(t *testing.T) {
	baseStart := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	for _, tc := range []struct {
		name   string
		origin int64
	}{
		{"negative_origin", -1000},
		{"epoch_origin", time.Date(1970, 1, 1, 0, 0, 5, 0, time.UTC).UnixNano()},
		{"unreasonable_future_origin", time.Date(2150, 1, 1, 0, 0, 0, 0, time.UTC).UnixNano()},
		{"origin_too_far_after_start", baseStart.Add(16 * time.Second).UnixNano()},
		{"origin_too_far_before_start", baseStart.Add(-16 * time.Second).UnixNano()},
	} {
		t.Run(tc.name, func(t *testing.T) {
			svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
				Start: baseStart, FrameOriginUnixNano: tc.origin,
				Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
			}, 45*time.Second)
			assertManualFallback(t, svc, rec, writeTelemetryFile(t, testTelemetryID))
			assertDirectOriginRejected(t, rec, tc.origin, baseStart)
		})
	}
}

func assertDirectOriginRejected(t *testing.T, rec recordinglibrary.Recording, origin int64, baseStart time.Time) {
	t.Helper()
	rec.FrameOriginUnixNano = origin
	match := pubgtelemetry.Match{
		ID: testMatchUUID, Map: "Baltic_Main",
		Start: baseStart.Add(10 * time.Second), End: baseStart.Add(4 * time.Minute),
	}
	saved := savedReview{
		MatchID: testMatchUUID, Start: match.Start, Duration: 45 * time.Second,
		Events: []savedEvent{{ID: "start", Label: "Match start", At: match.Start}},
	}
	if got := validatedAutoOrigin(rec, match, saved); got != 0 {
		t.Fatalf("validatedAutoOrigin = %d, want 0", got)
	}
}

func TestAutoAlignmentClockBoundaries(t *testing.T) {
	baseStart := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)

	t.Run("epoch_start_and_epoch_origin", func(t *testing.T) {
		epochStart := time.Date(1970, 1, 1, 0, 0, 1, 0, time.UTC)
		rec := recordinglibrary.Recording{
			Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
			Start: epochStart, FrameOriginUnixNano: epochStart.Add(time.Second).UnixNano(),
		}
		match := pubgtelemetry.Match{
			ID: testMatchUUID, Map: "Baltic_Main",
			Start: epochStart.Add(2 * time.Second), End: epochStart.Add(time.Minute),
		}
		saved := savedReview{
			MatchID: testMatchUUID, Start: match.Start, Duration: 30 * time.Second,
			Events: []savedEvent{{ID: "start", Label: "Match start", At: match.Start}},
		}
		if got := validatedAutoOrigin(rec, match, saved); got != 0 {
			t.Fatalf("epoch clock auto-aligned: %d", got)
		}
	})

	t.Run("origin_at_15s_tolerance_boundary", func(t *testing.T) {
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start:               baseStart,
			FrameOriginUnixNano: baseStart.Add(-15 * time.Second).UnixNano(),
			Match:               true,
			MatchID:             testMatchUUID,
			Map:                 "Baltic_Main",
		}, 45*time.Second)
		imported, err := svc.Import(context.Background(), rec.ID, writeTelemetryFile(t, testTelemetryID))
		if err != nil {
			t.Fatalf("Import() error = %v", err)
		}
		if !imported.Automatic || !imported.Events[0].Seekable || imported.Events[0].VideoTime != 25*time.Second {
			t.Fatalf("expected auto alignment at -15s boundary, got %+v", imported)
		}
	})
}

func TestSavedReviewSchemaV1Compatibility(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
		Start: start, Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
	}, 45*time.Second)

	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: svc.root})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = lib.Close() }()

	v1Unaligned := []byte(`{"version":1,"matchId":"` + testMatchUUID + `","player":"Tester","start":"2026-06-02T10:00:10Z","duration":45000000000,"events":[{"id":"start","label":"Match start","at":"2026-06-02T10:00:10Z"},{"id":"1","label":"Parachute landing","at":"2026-06-02T10:00:20Z"}]}`)
	if err := lib.SaveReview(rec.ID, recordinglibrary.ReviewUpdate{After: v1Unaligned}); err != nil {
		t.Fatal(err)
	}
	loaded, err := svc.Load(rec.ID)
	if err != nil || loaded.Automatic || loaded.Events[0].Seekable {
		t.Fatalf("v1 unaligned Load() = %+v, %v", loaded, err)
	}
	aligned, err := svc.Align(rec.ID, [2]Anchor{
		{EventID: "start", Position: 10 * time.Second},
		{EventID: "1", Position: 20 * time.Second},
	})
	if err != nil || aligned.Automatic || !aligned.Events[0].Seekable {
		t.Fatalf("Align() on v1 review = %+v, %v", aligned, err)
	}
	expectSeek(t, svc, seekFixture{
		recording: rec.ID,
		want:      seekExpectation{eventID: "1", path: rec.Path, at: 20 * time.Second},
	})
}

func TestSavedReviewValidationRejectsCorruptPayloads(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
		Start: start, Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
	}, 45*time.Second)

	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: svc.root})
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = lib.Close() }()

	for _, tc := range []struct {
		name string
		json string
	}{
		{"v1_with_frame_origin", `{"version":1,"matchId":"` + testMatchUUID + `","player":"Tester","start":"2026-06-02T10:00:10Z","duration":45000000000,"frameOriginUnixNano":1780394402000000000,"events":[{"id":"start","label":"Match start","at":"2026-06-02T10:00:10Z"}]}`},
		{"v2_negative_frame_origin", `{"version":2,"matchId":"` + testMatchUUID + `","player":"Tester","start":"2026-06-02T10:00:10Z","duration":45000000000,"frameOriginUnixNano":-1,"events":[{"id":"start","label":"Match start","at":"2026-06-02T10:00:10Z"}]}`},
		{"v2_epoch_frame_origin", `{"version":2,"matchId":"` + testMatchUUID + `","player":"Tester","start":"2026-06-02T10:00:10Z","duration":45000000000,"frameOriginUnixNano":5000000000,"events":[{"id":"start","label":"Match start","at":"2026-06-02T10:00:10Z"}]}`},
		{"v2_origin_without_match_id", `{"version":2,"player":"Tester","start":"2026-06-02T10:00:10Z","duration":45000000000,"frameOriginUnixNano":1780394402000000000,"events":[{"id":"start","label":"Match start","at":"2026-06-02T10:00:10Z"}]}`},
		{"v2_origin_out_of_range", `{"version":2,"matchId":"` + testMatchUUID + `","player":"Tester","start":"2026-06-02T10:00:10Z","duration":45000000000,"frameOriginUnixNano":1780390800000000000,"events":[{"id":"start","label":"Match start","at":"2026-06-02T10:00:10Z"}]}`},
		{"v3_unsupported_version", `{"version":3,"matchId":"` + testMatchUUID + `","player":"Tester","start":"2026-06-02T10:00:10Z","duration":45000000000,"events":[{"id":"start","label":"Match start","at":"2026-06-02T10:00:10Z"}]}`},
	} {
		t.Run(tc.name, func(t *testing.T) {
			prev, err := lib.LoadReview(rec.ID)
			if err != nil {
				t.Fatal(err)
			}
			if err := lib.SaveReview(rec.ID, recordinglibrary.ReviewUpdate{Before: prev, After: []byte(tc.json)}); err != nil {
				t.Fatal(err)
			}
			if _, err := svc.Load(rec.ID); !errors.Is(err, recordinglibrary.ErrInvalidReview) {
				t.Fatalf("Load(%s) = %v, want ErrInvalidReview", tc.name, err)
			}
		})
	}
}
