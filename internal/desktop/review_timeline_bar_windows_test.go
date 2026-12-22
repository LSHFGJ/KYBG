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

func TestComputeTimelineLayoutCompactAndExpanded(t *testing.T) {
	compact := computeTimelineLayout(600, false)
	if compact.zonesH != 0 || compact.trackLeft != timelineTrackPadX {
		t.Fatalf("unexpected compact layout: %+v", compact)
	}
	if compact.totalH != timelineRulerHeight+timelineCompactLaneHeight {
		t.Fatalf("got compact height %v, want %v", compact.totalH, timelineRulerHeight+timelineCompactLaneHeight)
	}

	expanded := computeTimelineLayout(600, true)
	if expanded.zonesH != timelineZoneOverlayHeight || expanded.rulerH != timelineExpandedRulerH {
		t.Fatalf("unexpected expanded layout: %+v", expanded)
	}
	if expanded.trackLeft != timelineTrackPadX || expanded.trackWidth != compact.trackWidth {
		t.Fatalf("expanded mode should keep full track width without left header: %+v vs %+v", expanded, compact)
	}
	if expanded.eventsY != expanded.rulerH || expanded.totalH != timelineExpandedRulerH+timelineEventLaneHeight {
		t.Fatalf("invalid expanded geometry: %+v", expanded)
	}
}

func TestTimelinePhaseBlueProgression(t *testing.T) {
	for _, palette := range []*sunbeam.Palette{sunbeam.Light(), sunbeam.Dark()} {
		var prevWashA, prevTopA uint8
		for i := range 8 {
			wash, topBar, _ := timelinePhaseColors(palette, i, 8)
			if wash == palette.Primary || topBar == palette.Primary {
				t.Fatalf("phase %d must not use Primary yellow", i)
			}
			if i > 0 && (wash.A <= prevWashA || topBar.A <= prevTopA) {
				t.Fatalf("phase %d blue alpha did not deepen: wash %d<=%d top %d<=%d", i, wash.A, prevWashA, topBar.A, prevTopA)
			}
			prevWashA, prevTopA = wash.A, topBar.A
		}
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
