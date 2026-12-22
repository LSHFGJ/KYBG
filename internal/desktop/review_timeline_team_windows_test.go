//go:build windows

package desktop

import (
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

func assertPrimaryBravoLane(t *testing.T, lane timelineLane) {
	t.Helper()
	if lane.ID != "p2" || !lane.Primary || lane.Label != "Bravo" {
		t.Fatalf("expected primary player first, got %+v", lane)
	}
	if len(lane.Markers) != 1 || lane.Markers[0].Kind != timelineKindSuccess || lane.Markers[0].Detail != "Bravo" {
		t.Fatalf("unexpected primary lane markers: %+v", lane.Markers)
	}
}

func TestExtractTeamTimelineLanes(t *testing.T) {
	t0 := time.Date(2026, 12, 22, 10, 0, 0, 0, time.UTC)
	duration := 20 * time.Minute
	p1 := pubgtelemetry.Player{ID: "p1", Name: "Alpha"}
	p2 := pubgtelemetry.Player{ID: "p2", Name: "Bravo"}
	p3 := pubgtelemetry.Player{ID: "p3", Name: "Charlie"}
	enemy := pubgtelemetry.Player{ID: "e1", Name: "Enemy"}

	replay := &pubgtelemetry.Replay{
		Match: pubgtelemetry.Match{
			Start: t0,
			End:   t0.Add(duration),
			Events: []pubgtelemetry.Event{
				{At: t0.Add(2 * time.Minute), Kind: pubgtelemetry.Landing, Attacker: p1},
				{At: t0.Add(5 * time.Minute), Kind: pubgtelemetry.Kill, Attacker: p2, Victim: enemy},
				{At: t0.Add(9 * time.Minute), Kind: pubgtelemetry.Kill, Attacker: enemy, Victim: p3},
			},
		},
		Teams:   map[string]int{"p1": 7, "p2": 7, "p3": 7, "e1": 12},
		Players: map[string]pubgtelemetry.Player{"p1": p1, "p2": p2, "p3": p3, "e1": enemy},
	}

	lanes := extractTeamTimelineLanes(replay, "p2", duration)
	if len(lanes) != 3 {
		t.Fatalf("got %d lanes, want 3", len(lanes))
	}
	assertPrimaryBravoLane(t, lanes[0])
	if lanes[1].ID != "p1" || lanes[2].ID != "p3" {
		t.Fatalf("expected alphabetical teammate order, got %s then %s", lanes[1].ID, lanes[2].ID)
	}
	if lanes[2].AliveEnd != 9*time.Minute {
		t.Fatalf("got Charlie AliveEnd %v, want 9m0s", lanes[2].AliveEnd)
	}
	if merged := mergeLaneMarkers(lanes); len(merged) != 3 {
		t.Fatalf("got %d merged markers, want 3", len(merged))
	}
}
