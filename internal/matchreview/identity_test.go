package matchreview

import (
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestRecordingMatchIDRejectsSameMapAndTime(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	rec := recordinglibrary.Recording{
		Match: true, Start: start, Map: "Baltic_Main",
		MatchID: "02345678-1234-4567-8123-456789abcdef",
	}
	match := pubgtelemetry.Match{
		ID:  "match.bro.airoyale.pc-2018-44.steam.squad.as.2026.06.02.10." + rec.MatchID,
		Map: rec.Map, Start: start.Add(8 * time.Second), End: start.Add(50 * time.Second),
	}
	length := 25 * time.Second
	if !matchesRecording(rec, match, length) {
		t.Fatal("the verified ID should match even if the server continued after the recording ended")
	}
	match.ID = "12345678-1234-4567-8123-456789abcdef"
	if matchesRecording(rec, match, length) {
		t.Fatal("wrong match with the same map and time passed")
	}
	match.ID = ""
	if matchesRecording(rec, match, length) {
		t.Fatal("missing telemetry ID passed known recording identity")
	}
}

func TestLegacyRecordingRequiresTemporalIntersection(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	rec := recordinglibrary.Recording{Match: true, Start: start, Map: "Baltic_Main"}
	match := pubgtelemetry.Match{
		Map: rec.Map, Start: start.Add(time.Minute), End: start.Add(2 * time.Minute),
	}
	duration := 25 * time.Second
	if matchesRecording(rec, match, duration) {
		t.Fatal("future match passed the wall-clock check")
	}
	match.Start = start.Add(-2 * time.Minute)
	if matchesRecording(rec, match, duration) {
		t.Fatal("active recording after the start cannot prove the opening is present")
	}
}

func TestLegacyRecordingRejectsLaterMatchInsideLongCapture(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	recording := recordinglibrary.Recording{Match: true, Start: start, Map: "Baltic_Main"}
	match := pubgtelemetry.Match{
		Map: recording.Map, Start: start.Add(20 * time.Minute), End: start.Add(21 * time.Minute),
	}
	if matchesRecording(recording, match, 25*time.Minute) {
		t.Fatal("a much later match in the same map was accepted for a legacy recording")
	}
	match.Start = start.Add(2 * time.Minute)
	if !matchesRecording(recording, match, 25*time.Minute) {
		t.Fatal("a legacy recording with a plausible start should allow manual verification")
	}
}
