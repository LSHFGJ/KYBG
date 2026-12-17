package main

import (
	"errors"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

type fakeWorld struct {
	query   func([]map3d.WorldJob)
	loaded  []map3d.Cell
	loadErr error
}

func (w *fakeWorld) LoadTile(x, z int32) error {
	w.loaded = append(w.loaded, map3d.Cell{X: x, Z: z})
	return w.loadErr
}

func (w *fakeWorld) QueryRayWorld(jobs []map3d.WorldJob) error {
	w.query(jobs)
	return nil
}

func TestLoadOverlappingTileBeforeMeasurement(t *testing.T) {
	w := &fakeWorld{}
	w.query = func(j []map3d.WorldJob) {
		if len(w.loaded) == 0 {
			j[1].Ray.State = int32(map3d.ErrMissing)
			j[1].X = 1
			return
		}
		j[0].Ray.State = 1
		j[0].Ray.HitRole = 2
		j[0].Ray.Metres = 0.88
		j[1].Ray.State = 0
	}
	probe := sample{kind: kindPosition, point: [3]float32{255, 7, 10}}
	got, err := measure(w, probe)
	if err != nil || got.status != "" || got.offset != 0.88 || got.hit.HitRole != 2 {
		t.Fatalf("unexpected slab: %+v, %v", got, err)
	}
	if len(w.loaded) != 1 || w.loaded[0] != (map3d.Cell{X: 1}) {
		t.Fatal(w.loaded)
	}
}

func TestMissingCoverageIsNotOpenSpace(t *testing.T) {
	w := &fakeWorld{query: func(j []map3d.WorldJob) { j[0].Ray.State = int32(map3d.ErrMissing) }}
	s := sample{kind: kindPosition}
	w.loadErr = map3d.ErrMissing
	if got, err := measure(w, s); err != nil || got.status != "missing_tile" {
		t.Fatal(got, err)
	}
	w.loadErr = nil
	if _, err := measure(w, s); !errors.Is(err, map3d.ErrBudget) {
		t.Fatalf("retry cycle should fail: %v", err)
	}
	w.loadErr = map3d.ErrFormat
	if _, err := measure(w, s); !errors.Is(err, map3d.ErrFormat) {
		t.Fatalf("bad tile should fail: %v", err)
	}
}

func TestDoorBaseIsNotAPlayerOrAWall(t *testing.T) {
	door := sample{kind: kindDoor, point: [3]float32{10, 4, 20}}
	w := &fakeWorld{query: func(j []map3d.WorldJob) {
		r := &j[0].Ray
		if r.Roles&(1<<1) != 0 || r.Roles&(1<<2) == 0 {
			t.Fatalf("door probe roles: %b", r.Roles)
		}
		r.State, r.HitRole = 1, 2
		r.Metres = r.Start[1] + 1.4 - door.point[1]
		if r.Metres <= 0.05 {
			t.Fatal("base skipped by endpoint exclusion")
		}
	}}
	if got, err := measure(w, door); err != nil || got.offset != 0 || got.status != "" {
		t.Fatal(got, err)
	}
}

func TestBelowGradeAndUnsupported(t *testing.T) {
	w := &fakeWorld{query: func(j []map3d.WorldJob) { j[1].Ray.State, j[1].Ray.Metres = 1, 2 }}
	s := sample{kind: kindPosition}
	if got, err := measure(w, s); err != nil || got.offset != -2 || got.status != "" {
		t.Fatal(got, err)
	}
	w.query = func(j []map3d.WorldJob) { j[1].Ray.State, j[1].Ray.HitRole = 1, 2 }
	if got, err := measure(w, s); err != nil || got.status != "no_support" {
		t.Fatal(got, err)
	}
}

func TestLowRoofAndDistantSlabRemainSeparate(t *testing.T) {
	w := &fakeWorld{query: func(j []map3d.WorldJob) {
		j[0].Ray = map3d.Job{State: 1, HitRole: 2, HitFloor: 1, Metres: 5.05}
		j[1].Ray = map3d.Job{State: 1, HitRole: 3, HitFloor: 1, Metres: 0.15}
	}}
	m, err := measure(w, sample{kind: kindPosition, point: [3]float32{10, 9.88, 20}})
	if err != nil {
		t.Fatal(err)
	}
	r := summarize([]measurement{m}, defaultTolerance, nil)
	if r.Flagged != 1 {
		t.Fatal(r)
	}
	e := r.Areas[0].Points[0]
	if e.Surface == nil || e.Surface.Role != 2 || e.Overhead == nil || e.Overhead.Role != 3 ||
		e.Overhead.Floor != 1 || e.Overhead.Clearance != 0.15 {
		t.Fatalf("missing vertical context: %+v", e)
	}
}

func TestScanExcludesOutOfBoundsAndPreservesInputOrder(t *testing.T) {
	area, _ := map3d.LookupMap("haven")
	rows := []sample{
		{kind: kindPosition, point: [3]float32{1076, 0, 500}},
		{kind: kindDoor, point: [3]float32{650, 1, 500}},
		{kind: kindPosition, point: [3]float32{-15, 0, -1}},
	}
	calls := 0
	world := &fakeWorld{query: func(j []map3d.WorldJob) { calls++ }}
	got, err := scan(world, area, rows)
	if err != nil || calls != 2 || got[0].status != outside {
		t.Fatal(err, calls, got)
	}
	for i, s := range rows {
		if got[i].sample != s {
			t.Fatalf("row %d changed: %+v", i, got[i])
		}
	}
}
