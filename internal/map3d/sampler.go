package map3d

import (
	"cmp"
	"maps"
	"math"
	"slices"
	"sort"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

const MaxInterpolationGap = 15 * time.Second

type SampleSource uint8

const (
	SamplePeriodic SampleSource = iota
	SampleEvent
	SampleInterpolated
)

// Sample distinguishes observed sources in Go. Both observed kinds use
// TrackSample in the view ABI. MovementHeading is the unit (east,south)
// direction of motion, zero if unavailable or stationary. It never reports aim.
type Sample struct {
	TrackPoint
	Source          SampleSource
	MovementHeading [2]float32
}

type keyframe struct {
	TrackPoint
	source SampleSource
}

// Sampler is an immutable match-relative index at the view's microsecond resolution.
type Sampler struct {
	tracks map[string][]keyframe
	teams  map[string]int
}

type transition struct {
	at      time.Time
	respawn bool
}

func transitions(r pubgtelemetry.Replay) map[string][]transition {
	byID := make(map[string][]transition)
	for _, e := range r.Match.Events {
		if e.Kind == pubgtelemetry.Kill {
			id := e.Victim.ID
			byID[id] = append(byID[id], transition{at: e.At})
		}
	}
	for _, e := range r.Events {
		if e.Kind == pubgtelemetry.Respawn {
			id := e.Attacker.ID
			byID[id] = append(byID[id], transition{at: e.At, respawn: true})
		}
	}
	for _, events := range byID {
		slices.SortStableFunc(events, func(a, b transition) int { return a.at.Compare(b.at) })
	}
	return byID
}

// NewSampler consumes the ordered tracks from ParseReplay. Only observations
// within the match window are eligible. IDs are local to this replay.
func NewSampler(r pubgtelemetry.Replay) *Sampler {
	s := &Sampler{tracks: make(map[string][]keyframe, len(r.Tracks)), teams: maps.Clone(r.Teams)}
	changes := transitions(r)
	for i, id := range slices.Sorted(maps.Keys(r.Tracks)) {
		b := trackBuilder{id: uint64(i + 1), changes: changes[id], split: true}
		for _, p := range r.Tracks[id] {
			if !p.At.Before(r.Match.Start) && !p.At.After(r.Match.End) {
				b.observe(p, p.At.Sub(r.Match.Start))
			}
		}
		s.tracks[id] = b.frames
	}
	return s
}

type trackBuilder struct {
	id          uint64
	changes     []transition
	frames      []keyframe
	split, dead bool
	death       time.Time
	last        time.Duration
}

func (b *trackBuilder) advance(at time.Time) {
	for len(b.changes) > 0 && !b.changes[0].at.After(at) {
		e := b.changes[0]
		b.changes = b.changes[1:]
		b.dead = !e.respawn
		b.death = e.at
		if e.respawn {
			b.split = true
		}
	}
}

func (b *trackBuilder) observe(p pubgtelemetry.Position, at time.Duration) {
	b.advance(p.At)
	// The exact elimination can be the last observed point of a life.
	if b.dead && !p.At.Equal(b.death) {
		return
	}
	world, ok := ToWorld(p.Location)
	if p.Missing || !ok || (!p.Alive && !b.dead) {
		b.split = true
		return
	}
	b.addFrame(p.Source, at, world)
}

func (b *trackBuilder) addFrame(source pubgtelemetry.PositionSource, at time.Duration, world [3]float32) {
	point := TrackPoint{AnonymousID: b.id, MatchUs: at.Microseconds(), World: world, Flags: TrackSample}
	frame := keyframe{TrackPoint: point, source: SamplePeriodic}
	if source == pubgtelemetry.EventPosition {
		frame.source = SampleEvent
	}
	if b.split || at-b.last > MaxInterpolationGap {
		frame.Flags |= TrackBreak
	}
	if b.push(frame) {
		b.last = at
	}
	b.split = false
}

// Collapse equal timestamps before append. The native buffer requires strictly
// increasing times for each ID. An event location wins over a periodic one.
func (b *trackBuilder) push(frame keyframe) bool {
	n := len(b.frames)
	if n > 0 && b.frames[n-1].MatchUs == frame.MatchUs {
		prev := &b.frames[n-1]
		if prev.source > frame.source {
			return false
		}
		frame.Flags |= prev.Flags & TrackBreak
		*prev = frame
	} else {
		b.frames = append(b.frames, frame)
	}
	return true
}

func connected(track []keyframe, i int) bool {
	return i >= 0 && i+1 < len(track) && track[i+1].Flags&TrackBreak == 0
}

// Sample looks up a player at a duration since LogMatchStart. Gaps and
// times outside observed segments have no position.
func (s *Sampler) Sample(playerID string, at time.Duration) (Sample, bool) {
	if at < 0 {
		return Sample{}, false
	}
	t := at.Microseconds()
	track := s.tracks[playerID]
	i := sort.Search(len(track), func(i int) bool { return track[i].MatchUs > t }) - 1
	if i < 0 {
		return Sample{}, false
	}
	a := track[i]
	result := Sample{TrackPoint: a.TrackPoint, Source: a.source}
	if a.MatchUs != t {
		if !connected(track, i) {
			return Sample{}, false
		}
		result = interpolate(a.TrackPoint, track[i+1].TrackPoint, t)
	}
	if !connected(track, i) {
		i--
	}
	if connected(track, i) {
		result.MovementHeading = movement(track[i].World, track[i+1].World)
	}
	return result, true
}

func interpolate(a, b TrackPoint, t int64) Sample {
	f := float64(t-a.MatchUs) / float64(b.MatchUs-a.MatchUs)
	for i := range a.World {
		a.World[i] = float32(float64(a.World[i])*(1-f) + float64(b.World[i])*f)
	}
	a.MatchUs = t
	a.Flags = TrackInterpolated
	return Sample{TrackPoint: a, Source: SampleInterpolated}
}

func movement(a, b [3]float32) [2]float32 {
	dx := float64(b[0]) - float64(a[0])
	dz := float64(b[2]) - float64(a[2])
	length := math.Hypot(dx, dz)
	if length == 0 {
		return [2]float32{}
	}
	return [2]float32{float32(dx / length), float32(dz / length)}
}

// TrackPoints returns a chronological copy suitable for View.Append. A break
// marks the first point of every segment, including each player's first point.
func (s *Sampler) TrackPoints() []TrackPoint {
	return s.TrackPointsFor("")
}

func (s *Sampler) TrackPointsFor(selfID string) []TrackPoint {
	n := 0
	for _, track := range s.tracks {
		n += len(track)
	}
	points := make([]TrackPoint, 0, n)
	for id, track := range s.tracks {
		flags := uint32(TrackTeamEnemy)
		if selfID != "" && id == selfID {
			flags = TrackTeamSelf
		} else if s.teams[selfID] > 0 && s.teams[id] == s.teams[selfID] {
			flags = TrackTeamMate
		}
		for _, frame := range track {
			point := frame.TrackPoint
			point.Flags |= flags
			points = append(points, point)
		}
	}
	slices.SortFunc(points, func(a, b TrackPoint) int {
		return cmp.Or(cmp.Compare(a.MatchUs, b.MatchUs), cmp.Compare(a.AnonymousID, b.AnonymousID))
	})
	return points
}
