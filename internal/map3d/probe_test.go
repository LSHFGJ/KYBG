package map3d

import (
	"math"
	"testing"
)

func TestFloorProbesStartBetweenStoreys(t *testing.T) {
	// With a 2.92 m storey and this observed height, the previous +2.4 m
	// start picked the slab overhead on its way down.
	for _, y := range []float32{-3.12, 0.88, 6.59} {
		point := [3]float32{12, y, 23}
		jobs := FloorProbes(point)
		for _, job := range jobs {
			checkVerticalOrigin(t, point, job.Ray)
		}
		if jobs[0].Ray.Finish[1]+1.4 >= y-1 || jobs[1].Ray.Finish[1]+1.4 <= y+2 {
			t.Fatalf("probes do not bracket both slabs: %+v", jobs)
		}
	}
}

func checkVerticalOrigin(t *testing.T, point [3]float32, ray Job) {
	t.Helper()
	for _, axis := range []int{0, 2} {
		if ray.Start[axis] != point[axis] || ray.Finish[axis] != point[axis] {
			t.Fatalf("probe moved laterally: %+v", ray)
		}
	}
	if math.Abs(float64(ray.Start[1])+1.4-float64(point[1])) > 1e-6 {
		t.Fatalf("probe missed original height %v: %+v", point[1], ray)
	}
	if ray.Floor != FloorAny || ray.Roles != RoleSolids {
		t.Fatalf("unexpected filter: %+v", ray)
	}
}
