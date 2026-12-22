//go:build windows

package desktop

import (
	"testing"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
)

func TestTimelineMarkerColorAvoidsPrimaryYellow(t *testing.T) {
	kinds := []timelineMarkerKind{
		timelineKindNeutral,
		timelineKindSuccess,
		timelineKindDanger,
		timelineKindWarning,
		timelineKindInfo,
	}
	for _, palette := range []*sunbeam.Palette{sunbeam.Light(), sunbeam.Dark()} {
		for _, kind := range kinds {
			if got := timelineMarkerColor(palette, kind); got == palette.Primary {
				t.Fatalf("timeline marker kind %d must not use Sunbeam Primary yellow", kind)
			}
		}
	}
}

func TestComputeTimelineLayoutSoloAndTeam(t *testing.T) {
	solo := computeTimelineLayout(600, 1)
	if solo.laneCount != 1 || solo.trackLeft != timelineTrackPadX {
		t.Fatalf("unexpected solo layout: %+v", solo)
	}
	if solo.totalH != timelineRulerHeight+timelineSoloLaneHeight {
		t.Fatalf("got solo height %v, want %v", solo.totalH, timelineRulerHeight+timelineSoloLaneHeight)
	}

	team := computeTimelineLayout(600, 4)
	if team.laneCount != 4 || team.laneH != timelineTeamLaneHeight {
		t.Fatalf("unexpected team layout: %+v", team)
	}
	if team.trackLeft != timelineTrackPadX || team.trackWidth != solo.trackWidth {
		t.Fatalf("team mode should keep full track width without left header: %+v vs %+v", team, solo)
	}
	if team.totalH != timelineRulerHeight+4*timelineTeamLaneHeight {
		t.Fatalf("got team height %v, want %v", team.totalH, timelineRulerHeight+4*timelineTeamLaneHeight)
	}
}

func TestTimelinePhaseBlueProgression(t *testing.T) {
	for _, palette := range []*sunbeam.Palette{sunbeam.Light(), sunbeam.Dark()} {
		z0Fill, z0Wash, _ := computePhaseColors(palette, phaseColorInput{phase: 0, coloredIdx: 0, totalZones: 9})
		if z0Fill.A != 0 || z0Wash.A != 0 {
			t.Fatalf("ZONE 0 must be uncolored, got fill=%+v wash=%+v", z0Fill, z0Wash)
		}
		var prevZoneA uint8
		for i := range 9 {
			zoneFill, _, _ := computePhaseColors(palette, phaseColorInput{phase: i + 1, coloredIdx: i, totalZones: 9})
			if zoneFill == palette.Primary {
				t.Fatalf("zone %d must not use Primary yellow", i+1)
			}
			if i > 0 && zoneFill.A <= prevZoneA+12 {
				t.Fatalf("zone %d blue step too small: %d vs prev %d", i+1, zoneFill.A, prevZoneA)
			}
			prevZoneA = zoneFill.A
		}
	}
}

func TestZoneLabelCandidates(t *testing.T) {
	got := zoneLabelCandidates(9)
	want := [3]string{"ZONE 9", "Z9", "9"}
	if got != want {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestTimelineScrubEliminatesJitter(t *testing.T) {
	var seeks []time.Duration
	toggles := 0
	playing := true
	duration := 10 * time.Minute
	makeProps := func() reviewTimelineProps {
		return reviewTimelineProps{
			Duration: duration,
			Playing:  playing,
			Ready:    true,
			Seek:     func(d time.Duration) { seeks = append(seeks, d) },
			TogglePlay: func(time.Time) {
				playing = !playing
				toggles++
			},
		}
	}

	var state reviewTimelineState
	t0 := time.Date(2026, 12, 21, 12, 0, 0, 0, time.UTC)

	// Start drag while playing: pauses playback and sends initial seek.
	state.updateScrub(t0, 2*time.Minute, makeProps())
	if playing || toggles != 1 || len(seeks) != 1 || seeks[0] != 2*time.Minute {
		t.Fatalf("unexpected scrub start: playing=%v toggles=%d seeks=%v", playing, toggles, seeks)
	}
	// Lagging Media Foundation position (30s) must not pull playhead back.
	if got := state.displayPosition(30*time.Second, duration, t0.Add(16*time.Millisecond)); got != 2*time.Minute {
		t.Fatalf("displayPosition = %v, want 2m0s", got)
	}

	// Move within throttle gap: optimistic position updates, Seek is throttled.
	state.updateScrub(t0.Add(16*time.Millisecond), 3*time.Minute, makeProps())
	if len(seeks) != 1 {
		t.Fatalf("expected seek to be throttled within gap, got %v", seeks)
	}
	if got := state.displayPosition(30*time.Second, duration, t0.Add(16*time.Millisecond)); got != 3*time.Minute {
		t.Fatalf("displayPosition = %v, want 3m0s", got)
	}

	// Release: fires exact final Seek(3m), resumes playback, holds against stale 30s.
	state.finishScrub(t0.Add(25*time.Millisecond), makeProps())
	if !playing || toggles != 2 || len(seeks) != 2 || seeks[1] != 3*time.Minute {
		t.Fatalf("unexpected scrub finish: playing=%v toggles=%d seeks=%v", playing, toggles, seeks)
	}
	if got := state.displayPosition(30*time.Second, duration, t0.Add(100*time.Millisecond)); got != 3*time.Minute {
		t.Fatalf("expected hold against stale position, got %v", got)
	}
	// Once player catches up within tolerance, live position takes over.
	if got := state.displayPosition(3*time.Minute+50*time.Millisecond, duration, t0.Add(120*time.Millisecond)); got != 3*time.Minute+50*time.Millisecond {
		t.Fatalf("expected live catch-up position, got %v", got)
	}
}
