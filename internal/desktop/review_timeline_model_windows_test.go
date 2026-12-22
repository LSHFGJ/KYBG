//go:build windows

package desktop

import (
	"fmt"
	"math"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

func assertEq[T comparable](t *testing.T, got, want T) {
	t.Helper()
	if got != want {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func assertNear(t *testing.T, got, want float32) {
	t.Helper()
	if math.Abs(float64(got-want)) > 0.05 {
		t.Fatalf("got %v, want ~%v", got, want)
	}
}

func intPtr(v int) *int { return &v }

func TestTimelineCoordinateMapping(t *testing.T) {
	dur := 10 * time.Minute
	assertEq(t, timelineXForTime(5*time.Minute, 0, 500), float32(0))
	assertEq(t, timelineXForTime(-time.Second, dur, 500), float32(0))
	assertEq(t, timelineXForTime(12*time.Minute, dur, 500), float32(500))
	midX := timelineXForTime(5*time.Minute, dur, 500)
	assertNear(t, midX, 250)
	assertEq(t, timelineTimeForX(100, 0, dur), time.Duration(0))
	assertEq(t, timelineTimeForX(-5, 500, dur), time.Duration(0))
	assertEq(t, timelineTimeForX(600, 500, dur), dur)
	assertEq(t, timelineTimeForX(midX, 500, dur), 5*time.Minute)
}

func TestBuildTimelineClustersAndHitTest(t *testing.T) {
	markers := []timelineMarker{
		{ID: "neg", Time: -time.Second, Kind: timelineKindDanger},
		{ID: "over", Time: 101 * time.Second, Kind: timelineKindDanger},
		{ID: "c1b", Time: 12 * time.Second, Kind: timelineKindWarning},
		{ID: "c1a", Time: 10 * time.Second, Kind: timelineKindInfo},
		{ID: "c1c", Time: 24 * time.Second, Kind: timelineKindDanger},
		{ID: "c2a", Time: 60 * time.Second, Kind: timelineKindNeutral},
		{ID: "c2b", Time: 64 * time.Second, Kind: timelineKindSuccess},
	}
	clusters := buildTimelineClusters(markers, 100*time.Second, 100)
	assertEq(t, len(clusters), 2)
	c0, c1 := clusters[0], clusters[1]
	assertEq(t, len(c0.Markers), 3)
	assertEq(t, c0.Time, 10*time.Second)
	assertEq(t, c0.StartTime, 10*time.Second)
	assertEq(t, c0.EndTime, 24*time.Second)
	assertEq(t, c0.PrimaryKind, timelineKindDanger)
	assertNear(t, c0.X, 46.0/3.0)
	assertEq(t, c1.PrimaryKind, timelineKindSuccess)
	assertNear(t, c1.X, 62)
	assertEq(t, findNearestCluster(clusters, 60, 5), 1)
	assertEq(t, findNearestCluster(clusters, 40, 5), -1)
}

func TestComputeTimelineTicks(t *testing.T) {
	assertEq(t, len(computeTimelineTicks(0, 500)), 0)
	short := computeTimelineTicks(90*time.Second, 880)
	assertEq(t, len(short), 6)
	assertEq(t, short[0], timelineTick{Time: 0, Label: "00:00", Major: true})
	assertEq(t, short[1].Time, 15*time.Second)
	med := computeTimelineTicks(10*time.Minute, 440)
	var majors, minors int
	for _, tk := range med {
		if tk.Major {
			majors++
		} else {
			minors++
		}
	}
	assertEq(t, majors, 5)
	assertEq(t, minors, 5)
	assertEq(t, med[1], timelineTick{Time: time.Minute, Major: false})
	assertEq(t, med[2], timelineTick{Time: 2 * time.Minute, Label: "02:00", Major: true})
}

func TestExtractZonePhaseSpans(t *testing.T) {
	start := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	zones := []pubgtelemetry.ZoneSnapshot{
		{At: start.Add(-10 * time.Second), Phase: intPtr(0)},
		{At: start.Add(1 * time.Minute), Phase: intPtr(1)},
		{At: start.Add(2 * time.Minute), Phase: intPtr(1)},
		{At: start.Add(4 * time.Minute), Phase: intPtr(2)},
		{At: start.Add(10 * time.Minute), Phase: intPtr(3)},
	}
	spans := extractZonePhaseSpans(zones, start, 10*time.Minute)
	assertEq(t, len(spans), 3)
	assertEq(t, spans[0], timelineSpan{Start: 0, End: time.Minute, Label: "ZONE 0", Index: 0})
	assertEq(t, spans[1], timelineSpan{Start: time.Minute, End: 4 * time.Minute, Label: "ZONE 1", Index: 1})
	assertEq(t, spans[2], timelineSpan{Start: 4 * time.Minute, End: 10 * time.Minute, Label: "ZONE 2", Index: 2})
	fallback := extractZonePhaseSpans([]pubgtelemetry.ZoneSnapshot{
		{ElapsedTime: 30, Phase: intPtr(1)},
		{ElapsedTime: 120, Phase: intPtr(2)},
	}, time.Time{}, 5*time.Minute)
	assertEq(t, len(fallback), 3)
	assertEq(t, fallback[0].Index, 0)
	assertEq(t, fallback[1].Start, 30*time.Second)
	assertEq(t, fallback[2].Start, 2*time.Minute)
}

func TestExtractReplayTimelineMarkersPlayerAndFallback(t *testing.T) {
	start := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	hero, foe := pubgtelemetry.Player{ID: "p1", Name: "Hero"}, pubgtelemetry.Player{ID: "p2", Name: "Foe"}
	replay := &pubgtelemetry.Replay{Match: pubgtelemetry.Match{
		Start: start,
		Events: []pubgtelemetry.Event{
			{At: start.Add(30 * time.Second), Kind: pubgtelemetry.Landing, Attacker: hero},
			{At: start.Add(2 * time.Minute), Kind: pubgtelemetry.Knock, Attacker: hero, Victim: foe},
			{At: start.Add(3 * time.Minute), Kind: pubgtelemetry.Kill, Finisher: hero, Victim: foe},
			{At: start.Add(5 * time.Minute), Kind: pubgtelemetry.Kill, Attacker: foe, Victim: hero},
		},
	}}
	got := extractReplayTimelineMarkers(replay, "p1", 10*time.Minute)
	assertEq(t, len(got), 4)
	assertEq(t, got[0].Label, "Landed")
	assertEq(t, got[0].TrackID, "phase")
	assertEq(t, got[0].Kind, timelineKindNeutral)
	assertEq(t, got[1].Label, "Knocked Foe")
	assertEq(t, got[1].Kind, timelineKindSuccess)
	assertEq(t, got[2].Label, "Eliminated Foe")
	assertEq(t, got[3].Label, "Eliminated by Foe")
	assertEq(t, got[3].Kind, timelineKindDanger)
	fb := extractReplayTimelineMarkers(replay, "observer-id", 10*time.Minute)
	assertEq(t, len(fb), 3)
	assertEq(t, fb[0].Kind, timelineKindWarning)
	assertEq(t, fb[1].Kind, timelineKindDanger)
}

func TestExtractReplayTimelineMarkersCap(t *testing.T) {
	start := time.Date(2026, 1, 1, 12, 0, 0, 0, time.UTC)
	events := make([]pubgtelemetry.Event, 0, 260)
	for i := range 260 {
		events = append(events, pubgtelemetry.Event{
			At:       start.Add(time.Duration(i) * time.Second),
			Kind:     pubgtelemetry.Kill,
			Attacker: pubgtelemetry.Player{ID: "a", Name: fmt.Sprintf("A%d", i)},
			Victim:   pubgtelemetry.Player{ID: "v", Name: fmt.Sprintf("V%d", i)},
		})
	}
	replay := &pubgtelemetry.Replay{Match: pubgtelemetry.Match{Start: start, Events: events}}
	got := extractReplayTimelineMarkers(replay, "", 10*time.Minute)
	assertEq(t, len(got), timelineFallbackCap)
	assertEq(t, got[0].Time, time.Duration(0))
	assertEq(t, got[len(got)-1].Time, 259*time.Second)
}

func TestBuildMatchReviewMarkers(t *testing.T) {
	events := []matchreview.Event{
		{ID: "skip-unseekable", Label: "Kill", VideoTime: time.Minute, Seekable: false},
		{ID: "skip-out", Label: "Kill", VideoTime: 12 * time.Minute, Seekable: true},
		{ID: "e1", Label: "Match start", VideoTime: 0, Seekable: true},
		{ID: "e2", Label: "Zone 2 closing", VideoTime: time.Minute, Seekable: true},
		{ID: "e3", Label: "Knocked down Foe", VideoTime: 2 * time.Minute, Seekable: true},
		{ID: "e4", Label: "Knocked down by Foe", VideoTime: 3 * time.Minute, Seekable: true},
		{ID: "e5", Label: "Eliminated", VideoTime: 4 * time.Minute, Seekable: true},
	}
	got := buildMatchReviewMarkers(events, 10*time.Minute)
	wantKinds := []timelineMarkerKind{
		timelineKindNeutral, timelineKindInfo, timelineKindSuccess, timelineKindDanger, timelineKindDanger,
	}
	assertEq(t, len(got), len(wantKinds))
	for i, want := range wantKinds {
		assertEq(t, got[i].Kind, want)
		assertEq(t, got[i].JumpEventID, got[i].ID)
	}
}

func TestPrevNextTimelineMarker(t *testing.T) {
	markers := []timelineMarker{
		{ID: "m3", Time: 30 * time.Second},
		{ID: "m1", Time: 10 * time.Second},
		{ID: "m2", Time: 20 * time.Second},
	}
	m, ok := prevTimelineMarker(markers, 20*time.Second+100*time.Millisecond)
	assertEq(t, ok, true)
	assertEq(t, m.ID, "m1")
	m, ok = prevTimelineMarker(markers, 20*time.Second+300*time.Millisecond)
	assertEq(t, ok, true)
	assertEq(t, m.ID, "m2")
	_, ok = prevTimelineMarker(markers, 10*time.Second)
	assertEq(t, ok, false)
	m, ok = nextTimelineMarker(markers, 20*time.Second-100*time.Millisecond)
	assertEq(t, ok, true)
	assertEq(t, m.ID, "m3")
	m, ok = nextTimelineMarker(markers, 20*time.Second-300*time.Millisecond)
	assertEq(t, ok, true)
	assertEq(t, m.ID, "m2")
	_, ok = nextTimelineMarker(markers, 30*time.Second)
	assertEq(t, ok, false)
}
