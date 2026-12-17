package main

import (
	"cmp"
	"math"
	"slices"
)

// Screening parameters, not claims about character dimensions or collision.
const (
	areaMetres    = 20
	doorTolerance = 0.35
	// Sparse matches or grossly shifted maps cannot calibrate themselves.
	minGroundSamples = 20
	minReference     = 0.4
	maxReference     = 1.3
	defaultReference = 0.90
)

type report struct {
	Map           string         `json:"map"`
	Variant       string         `json:"variant"`
	Periodic      int            `json:"raw_positions"`
	Counts        map[string]int `json:"observations"`
	GroundSamples int            `json:"ground_samples"`
	Observed      *float32       `json:"ground_median_m"`
	Reference     float32        `json:"player_reference_m"`
	Calibrated    bool           `json:"using_ground_median"`
	Fixed         bool           `json:"fixed_reference"`
	Tolerance     float32        `json:"player_tolerance_m"`
	DoorTolerance float32        `json:"door_base_tolerance_m"`
	AreaSize      int            `json:"area_size_m"`
	Flagged       int            `json:"flagged_observations"`
	Uncovered     int            `json:"uncovered_observations"`
	Areas         []area         `json:"review_areas"`
	Gaps          []evidence     `json:"coverage_gaps"`
}

type area struct {
	Reason  string     `json:"reason"`
	West    int        `json:"west_m"`
	North   int        `json:"north_m"`
	Players int        `json:"distinct_players"`
	Points  []evidence `json:"observations"`
}

type evidence struct {
	ActorType string     `json:"actor_type,omitempty"`
	Source    string     `json:"source"`
	AtMS      int64      `json:"match_ms"`
	World     [3]float32 `json:"east_up_south_m"`
	Gap       string     `json:"coverage,omitempty"`
	Surface   *surface   `json:"surface,omitempty"`
	Overhead  *overhead  `json:"overhead,omitempty"`
}

type overhead struct {
	Role      uint16  `json:"role"`
	Floor     int16   `json:"floor"`
	Clearance float32 `json:"clearance_m"`
}

type surface struct {
	Role     uint16  `json:"role"`
	Floor    int16   `json:"floor"`
	Height   float32 `json:"height_m"`
	Residual float32 `json:"residual_m"`
}

func (r *report) calibrate(rows []measurement) {
	var offsets []float32
	for _, m := range rows {
		r.Counts[m.kind]++
		if m.kind == kindPosition && m.status == "" && m.hit.HitRole == groundRole && m.offset > 0 {
			offsets = append(offsets, m.offset)
		}
	}
	n := len(offsets)
	r.GroundSamples = n
	r.Reference = defaultReference
	if n == 0 {
		return
	}
	slices.Sort(offsets)
	median := (offsets[(n-1)/2] + offsets[n/2]) / 2
	r.Observed = &median
	if n >= minGroundSamples && median >= minReference && median <= maxReference {
		r.Reference = median
		r.Calibrated = true
	}
}

func (r *report) classify(m measurement) (string, evidence) {
	e := evidence{Source: m.kind, ActorType: m.actorType, AtMS: m.at.Milliseconds(), World: m.point}
	e.Overhead = m.overhead
	if m.status != "" {
		return m.status, e
	}
	reference, tolerance := r.Reference, r.Tolerance
	if m.kind == kindDoor {
		reference, tolerance = 0, doorTolerance
	}
	delta := m.offset - reference
	e.Surface = &surface{Role: m.hit.HitRole, Floor: m.hit.HitFloor, Height: m.point[1] - m.offset, Residual: delta}
	switch {
	case delta > tolerance:
		return "above_surface", e
	case delta < -tolerance:
		return "below_surface", e
	default:
		return "", e
	}
}

type group struct {
	area
	players map[string]bool
}

type areaKey struct {
	west, north int
	reason      string
}

func bin(v float32) int {
	return int(math.Floor(float64(v)/areaMetres)) * areaMetres
}

func summarize(rows []measurement, tolerance float32, reference *float32) report {
	r := report{Counts: map[string]int{}, Tolerance: tolerance, DoorTolerance: doorTolerance,
		AreaSize: areaMetres, Areas: []area{}, Gaps: []evidence{}}
	r.calibrate(rows)
	if reference != nil {
		r.Reference, r.Fixed, r.Calibrated = *reference, true, false
	}
	groups := map[areaKey]*group{}
	for _, m := range rows {
		reason, e := r.classify(m)
		if reason == "" {
			continue
		}
		if reason == missingTile || reason == outside {
			e.Gap = reason
			r.Gaps = append(r.Gaps, e)
			continue
		}
		r.Flagged++
		key := areaKey{bin(m.point[0]), bin(m.point[2]), reason}
		g := groups[key]
		if g == nil {
			g = &group{area: area{Reason: reason, West: key.west, North: key.north}, players: map[string]bool{}}
			groups[key] = g
		}
		g.Points = append(g.Points, e)
		if m.player != "" {
			g.players[m.player] = true
		}
	}
	for _, g := range groups {
		g.Players = len(g.players)
		r.Areas = append(r.Areas, g.area)
	}
	r.Uncovered = len(r.Gaps)
	slices.SortFunc(r.Areas, compareAreas)
	return r
}

func compareAreas(a, b area) int {
	return cmp.Or(cmp.Compare(b.Players, a.Players), cmp.Compare(len(b.Points), len(a.Points)),
		cmp.Compare(a.West, b.West), cmp.Compare(a.North, b.North), cmp.Compare(a.Reason, b.Reason))
}
