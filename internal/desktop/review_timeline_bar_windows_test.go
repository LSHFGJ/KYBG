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

type scrubExpect struct {
	playing  bool
	toggles  int
	seeks    int
	lastSeek time.Duration
}

func assertScrubStatus(t *testing.T, got, want scrubExpect) {
	t.Helper()
	if got != want {
		t.Fatalf("scrub state = %+v, want %+v", got, want)
	}
}

func assertDisplayPos(t *testing.T, state *reviewTimelineState, actual time.Duration) func(want time.Duration, now time.Time) {
	return func(want time.Duration, now time.Time) {
		t.Helper()
		if got := state.displayPosition(actual, 10*time.Minute, now); got != want {
			t.Fatalf("displayPosition = %v, want %v", got, want)
		}
	}
}

func TestTimelineScrubEliminatesJitter(t *testing.T) {
	var seeks []time.Duration
	toggles, playing := 0, true
	makeProps := func() reviewTimelineProps {
		return reviewTimelineProps{
			Duration: 10 * time.Minute,
			Playing:  playing,
			Ready:    true,
			Seek:     func(d time.Duration) { seeks = append(seeks, d) },
			TogglePlay: func(time.Time) {
				playing = !playing
				toggles++
			},
		}
	}
	snapshot := func() scrubExpect {
		var last time.Duration
		if len(seeks) > 0 {
			last = seeks[len(seeks)-1]
		}
		return scrubExpect{playing: playing, toggles: toggles, seeks: len(seeks), lastSeek: last}
	}

	var state reviewTimelineState
	t0 := time.Date(2026, 12, 21, 12, 0, 0, 0, time.UTC)

	state.updateScrub(t0, 2*time.Minute, makeProps())
	assertScrubStatus(t, snapshot(), scrubExpect{playing: false, toggles: 1, seeks: 1, lastSeek: 2 * time.Minute})
	assertDisplayPos(t, &state, 30*time.Second)(2*time.Minute, t0.Add(16*time.Millisecond))

	state.updateScrub(t0.Add(16*time.Millisecond), 3*time.Minute, makeProps())
	assertScrubStatus(t, snapshot(), scrubExpect{playing: false, toggles: 1, seeks: 1, lastSeek: 2 * time.Minute})
	assertDisplayPos(t, &state, 30*time.Second)(3*time.Minute, t0.Add(16*time.Millisecond))

	state.finishScrub(t0.Add(25*time.Millisecond), makeProps())
	assertScrubStatus(t, snapshot(), scrubExpect{playing: true, toggles: 2, seeks: 2, lastSeek: 3 * time.Minute})
	assertDisplayPos(t, &state, 30*time.Second)(3*time.Minute, t0.Add(100*time.Millisecond))
	assertDisplayPos(t, &state, 3*time.Minute+50*time.Millisecond)(3*time.Minute+50*time.Millisecond, t0.Add(120*time.Millisecond))
}
