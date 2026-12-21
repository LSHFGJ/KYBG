//go:build windows

package desktop

import (
	"testing"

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
	if compact.headerWidth != 0 || compact.zonesH != 0 {
		t.Fatalf("unexpected compact layout: %+v", compact)
	}
	if compact.totalH != timelineRulerHeight+timelineCompactLaneHeight {
		t.Fatalf("got compact height %v, want %v", compact.totalH, timelineRulerHeight+timelineCompactLaneHeight)
	}

	expanded := computeTimelineLayout(600, true)
	if expanded.headerWidth != timelineHeaderWidth || expanded.zonesH != timelineZoneLaneHeight {
		t.Fatalf("unexpected expanded layout: %+v", expanded)
	}
	if expanded.eventsY != expanded.zonesY+expanded.zonesH || expanded.trackWidth <= 0 {
		t.Fatalf("invalid expanded geometry: %+v", expanded)
	}
}
