package main

import (
	"errors"
	"fmt"
	"slices"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

const (
	groundRole = 0
	slabRole   = 2
	hitState   = 1
	// Include the base even when the native 5 cm endpoint margin would skip it.
	doorLift = 0.25
	// Ground, slab, stairs, balcony and deck. A wall over a hinge is not a floor.
	doorSupports = 1<<groundRole | 1<<slabRole | 1<<4 | 1<<5 | 1<<8

	missingTile = "missing_tile"
	noSupport   = "no_support"
	outside     = "outside_extent"
)

type queryWorld interface {
	LoadTile(x, z int32) error
	QueryRayWorld([]map3d.WorldJob) error
}

type measurement struct {
	sample
	status   string
	offset   float32 // observed height minus surface height, in metres
	hit      map3d.Job
	overhead *overhead
}

// A neighbour can own geometry overhanging the nominal cell. Retry until all
// ray candidates are resident, but fail if the cache starts evicting them.
func query(w queryWorld, jobs []map3d.WorldJob) error {
	var loaded []map3d.Cell
	for {
		if err := w.QueryRayWorld(jobs); err != nil {
			return err
		}
		i := slices.IndexFunc(jobs, func(j map3d.WorldJob) bool { return j.Ray.State < 0 })
		if i < 0 {
			return nil
		}
		job := jobs[i]
		if code := map3d.Status(job.Ray.State); code != map3d.ErrMissing {
			return code
		}
		cell := map3d.Cell{X: job.X, Z: job.Z}
		if slices.Contains(loaded, cell) {
			return map3d.ErrBudget
		}
		if err := w.LoadTile(cell.X, cell.Z); err != nil {
			return err
		}
		loaded = append(loaded, cell)
	}
}

func measure(w queryWorld, s sample) (measurement, error) {
	m := measurement{sample: s}
	start := s.point
	if s.kind == kindDoor {
		start[1] += doorLift
	}
	jobs := map3d.FloorProbes(start)
	if s.kind == kindDoor {
		for i := range jobs {
			jobs[i].Ray.Roles = doorSupports
		}
	}
	if err := query(w, jobs); errors.Is(err, map3d.ErrMissing) {
		m.status = missingTile
		return m, nil
	} else if err != nil {
		return m, err
	}
	m.record(jobs[0].Ray, jobs[1].Ray, start[1]-s.point[1])
	return m, nil
}

func (m *measurement) record(down, up map3d.Job, lift float32) {
	if m.kind != kindDoor && up.State == hitState && up.HitRole != groundRole {
		m.overhead = &overhead{Role: up.HitRole, Floor: up.HitFloor, Clearance: up.Metres}
	}
	switch {
	case down.State == hitState:
		m.hit, m.offset = down, down.Metres-lift
	case up.State == hitState && up.HitRole == groundRole:
		m.hit, m.offset = up, -up.Metres-lift
	default:
		m.status = noSupport
	}
}

func scan(w queryWorld, area map3d.Map, samples []sample) ([]measurement, error) {
	// Visit one tile at a time to avoid reloading the map for every timestamp.
	byCell := make(map[map3d.Cell][]int)
	out := make([]measurement, len(samples))
	for i, s := range samples {
		cell, ok := area.CellAt(float64(s.point[0]), float64(s.point[2]))
		if !ok {
			out[i] = measurement{sample: s, status: outside}
			continue
		}
		byCell[cell] = append(byCell[cell], i)
	}
	for cell, indices := range byCell {
		for _, i := range indices {
			m, err := measure(w, samples[i])
			if err != nil {
				return nil, fmt.Errorf("probe cell %v at %s: %w", cell, samples[i].at, err)
			}
			out[i] = m
		}
	}
	return out, nil
}
