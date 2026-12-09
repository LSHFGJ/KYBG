package matchreview

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestUseAutomaticAlignmentRestoresClockAlignment(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
		Start:               start,
		FrameOriginUnixNano: start.Add(2 * time.Second).UnixNano(),
		Match:               true,
		MatchID:             testMatchUUID,
		Map:                 "Baltic_Main",
	}, 45*time.Second)

	imported := mustImportReview(t, svc, rec)
	assertAutomaticReview(t, imported)

	aligned := mustAlignReview(t, svc, rec, [2]Anchor{
		{EventID: "1", Position: 19 * time.Second},
		{EventID: "2", Position: 29 * time.Second},
	})
	assertManualReview(t, aligned)
	if !aligned.AutomaticAvailable {
		t.Fatalf("review = %+v, want the saved clock origin kept", aligned)
	}

	restored := mustUseAutomaticAlignment(t, svc, rec)
	assertAutomaticReview(t, restored)
	assertAutomaticReview(t, mustLoadReview(t, svc, rec))
	expectSeek(t, svc, seekFixture{
		recording: rec.ID,
		want:      seekExpectation{eventID: "start", path: rec.Path, at: 8 * time.Second},
	})
}

func TestUseAutomaticAlignmentKeepsAnchorsWithoutOrigin(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
		Start: start, Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
	}, 45*time.Second)
	imported := mustImportReview(t, svc, rec)
	assertUnalignedReview(t, imported)
	assertOriginUnavailable(t, imported)
	anchors := [2]Anchor{
		{EventID: "start", Position: 5 * time.Second},
		{EventID: "1", Position: 15 * time.Second},
	}
	mustAlignReview(t, svc, rec, anchors)

	if _, err := svc.UseAutomaticAlignment(rec.ID); !errors.Is(err, ErrAutomatic) {
		t.Fatalf("UseAutomaticAlignment() error = %v, want ErrAutomatic", err)
	}
	loaded := mustLoadReview(t, svc, rec)
	assertManualReview(t, loaded)
	assertOriginUnavailable(t, loaded)
	expectSeek(t, svc, seekFixture{
		recording: rec.ID,
		want:      seekExpectation{eventID: "start", path: rec.Path, at: 5 * time.Second},
	})
}

func TestUseAutomaticAlignmentRejectsAlignedWithoutAnchors(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
		Start:               start,
		FrameOriginUnixNano: start.Add(2 * time.Second).UnixNano(),
		Match:               true,
		MatchID:             testMatchUUID,
		Map:                 "Baltic_Main",
	}, 45*time.Second)
	mustImportReview(t, svc, rec)

	if _, err := svc.UseAutomaticAlignment(rec.ID); !errors.Is(err, ErrAutomatic) {
		t.Fatalf("UseAutomaticAlignment() error = %v, want ErrAutomatic", err)
	}
	assertAutomaticReview(t, mustLoadReview(t, svc, rec))
}

func mustImportReview(t *testing.T, svc *Service, rec recordinglibrary.Recording) Review {
	t.Helper()
	imported, err := svc.Import(context.Background(), rec.ID, writeTelemetryFile(t, testTelemetryID))
	if err != nil {
		t.Fatalf("Import() error = %v", err)
	}
	return imported
}

func mustAlignReview(t *testing.T, svc *Service, rec recordinglibrary.Recording, anchors [2]Anchor) Review {
	t.Helper()
	aligned, err := svc.Align(rec.ID, anchors)
	if err != nil {
		t.Fatalf("Align() error = %v", err)
	}
	return aligned
}

func mustUseAutomaticAlignment(t *testing.T, svc *Service, rec recordinglibrary.Recording) Review {
	t.Helper()
	restored, err := svc.UseAutomaticAlignment(rec.ID)
	if err != nil {
		t.Fatalf("UseAutomaticAlignment() error = %v", err)
	}
	return restored
}

func mustLoadReview(t *testing.T, svc *Service, rec recordinglibrary.Recording) Review {
	t.Helper()
	loaded, err := svc.Load(rec.ID)
	if err != nil {
		t.Fatalf("Load() error = %v", err)
	}
	return loaded
}

func assertAutomaticReview(t *testing.T, review Review) {
	t.Helper()
	if !review.Automatic {
		t.Fatalf("review = %+v, want the recording clock alignment", review)
	}
	if len(review.Anchors) != 0 {
		t.Fatalf("review = %+v, want no manual anchors", review)
	}
}

func assertManualReview(t *testing.T, review Review) {
	t.Helper()
	if review.Automatic {
		t.Fatalf("review = %+v, want a manual alignment", review)
	}
	if len(review.Anchors) != 2 {
		t.Fatalf("review = %+v, want two anchors", review)
	}
}

func assertUnalignedReview(t *testing.T, review Review) {
	t.Helper()
	if review.Automatic || len(review.Anchors) != 0 {
		t.Fatalf("review = %+v, want the unaligned import", review)
	}
}

func assertOriginUnavailable(t *testing.T, review Review) {
	t.Helper()
	if review.AutomaticAvailable {
		t.Fatalf("review = %+v, want no saved clock origin", review)
	}
}
