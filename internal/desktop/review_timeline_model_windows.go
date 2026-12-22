//go:build windows

package desktop

import (
	"cmp"
	"fmt"
	"math"
	"slices"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

const (
	timelineClusterGapPx, timelineTickSpacingPx float32 = 14, 88
	timelineStepThreshold                               = 250 * time.Millisecond
	timelineFallbackCap                                 = 200
)

type timelineMarkerKind uint8

const (
	timelineKindNeutral timelineMarkerKind = iota
	timelineKindSuccess
	timelineKindDanger
	timelineKindWarning
	timelineKindInfo
)

type timelineMarker struct {
	ID                   string
	Time                 time.Duration
	Label, Detail        string
	Kind                 timelineMarkerKind
	TrackID, JumpEventID string
}

type timelineSpan struct {
	Start, End time.Duration
	Label      string
	Index      int
}

type timelineTick struct {
	Time  time.Duration
	Label string
	Major bool
}

type timelineCluster struct {
	X                        float32
	Time, StartTime, EndTime time.Duration
	PrimaryKind              timelineMarkerKind
	Markers                  []timelineMarker
}

var timelineKindRank = [...]int{timelineKindNeutral: 0, timelineKindInfo: 1, timelineKindSuccess: 2, timelineKindWarning: 3, timelineKindDanger: 4}

func timelineXForTime(at, duration time.Duration, widthPx float32) float32 {
	if duration <= 0 || widthPx <= 0 {
		return 0
	}
	return float32(float64(max(time.Duration(0), min(at, duration))) / float64(duration) * float64(widthPx))
}

func timelineTimeForX(x, widthPx float32, duration time.Duration) time.Duration {
	if duration <= 0 || widthPx <= 0 || x <= 0 {
		return 0
	}
	return time.Duration(math.Round(float64(min(x, widthPx)) / float64(widthPx) * float64(duration)))
}

func buildTimelineClusters(markers []timelineMarker, duration time.Duration, widthPx float32) []timelineCluster {
	if duration <= 0 || widthPx <= 0 || len(markers) == 0 {
		return nil
	}
	valid := slices.DeleteFunc(slices.Clone(markers), func(m timelineMarker) bool { return m.Time < 0 || m.Time > duration })
	slices.SortStableFunc(valid, func(a, b timelineMarker) int { return cmp.Compare(a.Time, b.Time) })
	clusters, anchorX, sumX := make([]timelineCluster, 0, len(valid)), float32(0), float32(0)
	for _, m := range valid {
		x := timelineXForTime(m.Time, duration, widthPx)
		if len(clusters) == 0 || x-anchorX > timelineClusterGapPx {
			clusters = append(clusters, timelineCluster{X: x, Time: m.Time, StartTime: m.Time, EndTime: m.Time, PrimaryKind: m.Kind, Markers: []timelineMarker{m}})
			anchorX, sumX = x, x
			continue
		}
		cur := &clusters[len(clusters)-1]
		cur.Markers, cur.EndTime = append(cur.Markers, m), m.Time
		sumX += x
		cur.X = sumX / float32(len(cur.Markers))
		if timelineKindRank[m.Kind] > timelineKindRank[cur.PrimaryKind] {
			cur.PrimaryKind = m.Kind
		}
	}
	return clusters
}

func findNearestCluster(clusters []timelineCluster, x, hitRadius float32) int {
	best, bestDist := -1, float32(0)
	for i, c := range clusters {
		if dist := float32(math.Abs(float64(c.X - x))); hitRadius >= 0 && dist <= hitRadius && (best < 0 || dist < bestDist) {
			best, bestDist = i, dist
		}
	}
	return best
}

func computeTimelineTicks(duration time.Duration, widthPx float32) []timelineTick {
	if duration <= 0 || widthPx <= 0 {
		return nil
	}
	steps := [...]time.Duration{15 * time.Second, 30 * time.Second, time.Minute, 2 * time.Minute, 5 * time.Minute, 10 * time.Minute}
	minStep, step := duration/time.Duration(max(1, int(widthPx/timelineTickSpacingPx))), 10*time.Minute
	if idx := slices.IndexFunc(steps[:], func(s time.Duration) bool { return s >= minStep }); idx >= 0 {
		step = steps[idx]
	}
	ticks := make([]timelineTick, 0, int(duration/step)*2+2)
	for t := time.Duration(0); t < duration; t += step {
		ticks = append(ticks, timelineTick{Time: t, Label: reviewTimelineClock(t), Major: true})
		if step >= time.Minute && t+step/2 < duration {
			ticks = append(ticks, timelineTick{Time: t + step/2})
		}
	}
	return ticks
}

func collectZonePhaseSpans(zones []pubgtelemetry.ZoneSnapshot, matchStart time.Time, duration time.Duration) []timelineSpan {
	raw := make([]timelineSpan, 0, len(zones))
	for _, z := range zones {
		if z.Phase == nil || *z.Phase <= 0 {
			continue
		}
		at := z.At.Sub(matchStart)
		if matchStart.IsZero() || z.At.IsZero() {
			at = time.Duration(z.ElapsedTime * float64(time.Second))
		}
		raw = append(raw, timelineSpan{Start: max(time.Duration(0), min(at, duration)), Label: fmt.Sprintf("ZONE %d", *z.Phase), Index: *z.Phase})
	}
	slices.SortStableFunc(raw, func(a, b timelineSpan) int { return cmp.Compare(a.Start, b.Start) })
	return raw
}

func extractZonePhaseSpans(zones []pubgtelemetry.ZoneSnapshot, matchStart time.Time, duration time.Duration) []timelineSpan {
	if duration <= 0 || len(zones) == 0 {
		return nil
	}
	var spans []timelineSpan
	for _, pt := range collectZonePhaseSpans(zones, matchStart, duration) {
		if n := len(spans); n == 0 || spans[n-1].Index != pt.Index {
			if n > 0 {
				spans[n-1].End = pt.Start
			}
			spans = append(spans, pt)
		}
	}
	if n := len(spans); n > 0 {
		spans[n-1].End = duration
	}
	spans = slices.DeleteFunc(spans, func(s timelineSpan) bool { return s.End <= s.Start })
	if len(spans) > 0 && spans[0].Start > 0 {
		spans = append([]timelineSpan{{Start: 0, End: spans[0].Start, Label: "ZONE 0", Index: 0}}, spans...)
	}
	return spans
}

func timelineActorName(p pubgtelemetry.Player) string { return cmp.Or(p.Name, p.ID, "unknown") }

func killActorName(e pubgtelemetry.Event) string {
	return cmp.Or(e.Attacker.Name, e.Attacker.ID, e.Finisher.Name, e.Finisher.ID, e.Knocker.Name, e.Knocker.ID, "unknown")
}

func replayVerb(kill bool, knockVerb, killVerb string) string {
	if kill {
		return killVerb
	}
	return knockVerb
}

func classifyPlayerReplayEvent(e pubgtelemetry.Event, playerID string) (timelineMarker, bool) {
	if e.Kind == pubgtelemetry.Landing && e.Attacker.ID == playerID {
		return timelineMarker{Label: "Landed", Kind: timelineKindNeutral, TrackID: "phase"}, true
	}
	if e.Kind != pubgtelemetry.Kill && e.Kind != pubgtelemetry.Knock {
		return timelineMarker{}, false
	}
	if e.Victim.ID == playerID {
		return timelineMarker{Label: replayVerb(e.Kind == pubgtelemetry.Kill, "Downed by ", "Eliminated by ") + killActorName(e), Kind: timelineKindDanger, TrackID: "combat"}, true
	}
	if e.Attacker.ID == playerID || e.Knocker.ID == playerID || e.Finisher.ID == playerID {
		return timelineMarker{Label: replayVerb(e.Kind == pubgtelemetry.Kill, "Knocked ", "Eliminated ") + timelineActorName(e.Victim), Kind: timelineKindSuccess, TrackID: "combat"}, true
	}
	return timelineMarker{}, false
}

func extractFallbackReplayMarkers(replay *pubgtelemetry.Replay, duration time.Duration) []timelineMarker {
	var all, kills []int
	for i, e := range replay.Match.Events {
		if e.Kind == pubgtelemetry.Kill {
			all, kills = append(all, i), append(kills, i)
		} else if e.Kind == pubgtelemetry.Knock {
			all = append(all, i)
		}
	}
	chosen := all
	if len(chosen) > timelineFallbackCap && len(kills) > 0 {
		chosen = kills
	}
	n, count := len(chosen), min(len(chosen), timelineFallbackCap)
	out := make([]timelineMarker, 0, count)
	for i := range count {
		idx := chosen[i]
		if n > count {
			idx = chosen[i*(n-1)/(count-1)]
		}
		e := replay.Match.Events[idx]
		kind, label := timelineKindWarning, timelineActorName(e.Attacker)+" knocked "+timelineActorName(e.Victim)
		if e.Kind == pubgtelemetry.Kill {
			kind, label = timelineKindDanger, killActorName(e)+" eliminated "+timelineActorName(e.Victim)
		}
		out = append(out, timelineMarker{ID: fmt.Sprintf("replay-%s-%d", e.Kind, idx), Time: max(time.Duration(0), min(e.At.Sub(replay.Match.Start), duration)), Label: label, Kind: kind, TrackID: "combat"})
	}
	return out
}

func extractReplayTimelineMarkers(replay *pubgtelemetry.Replay, playerID string, duration time.Duration) []timelineMarker {
	if replay == nil || duration <= 0 || len(replay.Match.Events) == 0 {
		return nil
	}
	var markers []timelineMarker
	for idx, e := range replay.Match.Events {
		if playerID == "" {
			break
		}
		if m, ok := classifyPlayerReplayEvent(e, playerID); ok {
			m.ID, m.Time = fmt.Sprintf("replay-%s-%d", e.Kind, idx), max(time.Duration(0), min(e.At.Sub(replay.Match.Start), duration))
			markers = append(markers, m)
		}
	}
	if len(markers) == 0 {
		markers = extractFallbackReplayMarkers(replay, duration)
	}
	slices.SortStableFunc(markers, func(a, b timelineMarker) int { return cmp.Compare(a.Time, b.Time) })
	return markers
}

func classifyReviewLabel(label string) (timelineMarkerKind, string) {
	lower := strings.ToLower(label)
	has := func(words []string) bool {
		return slices.ContainsFunc(words, func(w string) bool { return strings.Contains(lower, w) })
	}
	switch {
	case strings.Contains(lower, "knocked down ") && !strings.Contains(lower, "knocked down by"):
		return timelineKindSuccess, "combat"
	case has([]string{"death", "eliminated", "knocked by", "down"}):
		return timelineKindDanger, "combat"
	case has([]string{"kill", "knock", "revive"}):
		return timelineKindSuccess, "combat"
	case has([]string{"phase", "zone", "circle"}):
		return timelineKindInfo, "phase"
	}
	return timelineKindNeutral, "review"
}

func buildMatchReviewMarkers(events []matchreview.Event, duration time.Duration) []timelineMarker {
	var markers []timelineMarker
	for i, e := range events {
		if duration <= 0 || !e.Seekable || e.VideoTime < 0 || e.VideoTime > duration {
			continue
		}
		kind, track := classifyReviewLabel(e.Label)
		markers = append(markers, timelineMarker{ID: cmp.Or(e.ID, fmt.Sprintf("review-%d", i)), Time: e.VideoTime, Label: e.Label, Kind: kind, TrackID: track, JumpEventID: e.ID})
	}
	return markers
}

func prevTimelineMarker(markers []timelineMarker, position time.Duration) (timelineMarker, bool) {
	cutoff, best, found := position-timelineStepThreshold, timelineMarker{}, false
	for _, m := range markers {
		if m.Time < cutoff && (!found || m.Time >= best.Time) {
			best, found = m, true
		}
	}
	return best, found
}

func nextTimelineMarker(markers []timelineMarker, position time.Duration) (timelineMarker, bool) {
	cutoff, best, found := position+timelineStepThreshold, timelineMarker{}, false
	for _, m := range markers {
		if m.Time > cutoff && (!found || m.Time < best.Time) {
			best, found = m, true
		}
	}
	return best, found
}
