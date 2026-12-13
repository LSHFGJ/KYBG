package map3d

import (
	"math"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

var epoch = time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)

func periodic(second int, x, y float64) pubgtelemetry.Position {
	return pubgtelemetry.Position{
		At: epoch.Add(time.Duration(second) * time.Second), Alive: true,
		Location: pubgtelemetry.Location{X: x, Y: y, Z: 100},
	}
}

func replay(points ...pubgtelemetry.Position) pubgtelemetry.Replay {
	return pubgtelemetry.Replay{
		Match:  pubgtelemetry.Match{Start: epoch, End: epoch.Add(time.Minute)},
		Tracks: map[string][]pubgtelemetry.Position{"p": points},
	}
}

func TestSampleKindsAndHeading(t *testing.T) {
	a, b := periodic(0, 100, 200), periodic(15, 400, 600)
	b.Source = pubgtelemetry.EventPosition
	b.Location.Z = 500
	s := NewSampler(replay(a, b))
	for _, tc := range []struct {
		at     time.Duration
		source SampleSource
		flags  uint32
		pos    [3]float32
	}{
		{0, SamplePeriodic, TrackSample | TrackBreak, [3]float32{1, 1, 2}},
		{7500 * time.Millisecond, SampleInterpolated, TrackInterpolated, [3]float32{2.5, 3, 4}},
		{15 * time.Second, SampleEvent, TrackSample, [3]float32{4, 5, 6}},
	} {
		got, ok := s.Sample("p", tc.at)
		if !ok || got.Source != tc.source || got.Flags != tc.flags || got.World != tc.pos {
			t.Fatal(got)
		}
		if got.MovementHeading != [2]float32{0.6, 0.8} || got.MatchUs != tc.at.Microseconds() {
			t.Fatal(got)
		}
	}
}

func TestSampleRejectsGaps(t *testing.T) {
	b := periodic(15, 100, 200)
	b.At = b.At.Add(time.Microsecond)
	s := NewSampler(replay(periodic(-1, 50, 20), periodic(0, 10, 20), b, periodic(61, 200, 400)))
	for _, at := range []time.Duration{-time.Second, time.Second, 15 * time.Second, 16 * time.Second, 61 * time.Second} {
		if _, ok := s.Sample("p", at); ok {
			t.Errorf("extrapolated at %s", at)
		}
	}
	if _, ok := s.Sample("absent", 0); ok {
		t.Fatal("unknown player")
	}
	points := s.TrackPoints()
	if len(points) != 2 || points[1].Flags&TrackBreak == 0 {
		t.Fatal(points)
	}
}

func TestSampleMissingOrDead(t *testing.T) {
	missing := periodic(2, 0, 0)
	missing.Missing = true
	dead := periodic(2, 0, 0)
	dead.Alive = false
	for _, mid := range []pubgtelemetry.Position{missing, dead, periodic(2, math.NaN(), 123)} {
		s := NewSampler(replay(periodic(1, 50, 50), mid, periodic(3, 75, 75)))
		if _, ok := s.Sample("p", 2*time.Second); ok {
			t.Fatal(mid)
		}
		got, ok := s.Sample("p", 3*time.Second)
		if !ok || got.Flags&TrackBreak == 0 || got.MovementHeading != [2]float32{} {
			t.Fatal(got)
		}
	}
}

func TestSampleDeathAndReturn(t *testing.T) {
	player := pubgtelemetry.Player{ID: "p"}
	last := periodic(3, 200, 0)
	last.Alive = false
	last.Source = pubgtelemetry.EventPosition
	r := replay(periodic(1, 100, 0), last, periodic(5, 300, 0), periodic(10, 400, 0), periodic(12, 400, 0))
	r.Match.Events = []pubgtelemetry.Event{{Kind: pubgtelemetry.Kill, At: last.At, Victim: player}}
	r.Events = []pubgtelemetry.ReplayEvent{{Kind: pubgtelemetry.Respawn, At: epoch.Add(9 * time.Second), Attacker: player}}
	s := NewSampler(r)
	for _, sec := range []int{4, 5, 8, 9} {
		if _, ok := s.Sample("p", time.Duration(sec)*time.Second); ok {
			t.Fatal(sec)
		}
	}
	if got, ok := s.Sample("p", 3*time.Second); !ok || got.Source != SampleEvent {
		t.Fatal(got)
	}
	points := s.TrackPoints()
	if len(points) != 4 || points[2].Flags&TrackBreak == 0 {
		t.Fatal(points)
	}
	if got, ok := s.Sample("p", 11*time.Second); !ok || got.MovementHeading != [2]float32{} {
		t.Fatal(got)
	}
}

func TestDeathWithoutLocation(t *testing.T) {
	r := replay(periodic(1, 100, 0), periodic(5, 300, 0))
	r.Match.Events = []pubgtelemetry.Event{{Kind: pubgtelemetry.Kill, At: epoch.Add(3 * time.Second), Victim: pubgtelemetry.Player{ID: "p"}}}
	if _, ok := NewSampler(r).Sample("p", 2*time.Second); ok {
		t.Fatal("bridged elimination")
	}
}

func TestTrackBatchDeduplicatesAtMicroseconds(t *testing.T) {
	point := periodic(0, 90, 0)
	point.Source = pubgtelemetry.EventPosition
	dup := periodic(0, 75, 15)
	dup.At = dup.At.Add(time.Nanosecond)
	r := replay(point, dup, periodic(3, 300, 0))
	r.Tracks["q"] = []pubgtelemetry.Position{periodic(1, 50, 0)}
	s := NewSampler(r)
	batch := s.TrackPoints()
	if len(batch) != 3 || batch[0].World[0] != 0.9 || batch[2].MatchUs != 3000000 {
		t.Fatal(batch)
	}
	if batch[0].AnonymousID == batch[1].AnonymousID || batch[0].AnonymousID != batch[2].AnonymousID {
		t.Fatal(batch)
	}
	if batch[0].AnonymousID == 0 || batch[1].MatchUs != 1000000 {
		t.Fatal(batch)
	}
}
