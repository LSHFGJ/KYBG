//go:build windows

package desktop

import (
	"errors"
	"math"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

func TestMap3DCameraOrthonormalAndProjection(t *testing.T) {
	state := newMap3DCameraState()
	state.target = [3]float64{100, 20, 300}
	state.yaw = 0.5
	state.pitch = 0.7
	state.distance = 150

	cam := state.buildCamera(1600, 900)
	// Extract rotation rows (right, up, back) from column-major padded columns.
	right := [3]float64{float64(cam.Rotation[0]), float64(cam.Rotation[4]), float64(cam.Rotation[8])}
	up := [3]float64{float64(cam.Rotation[1]), float64(cam.Rotation[5]), float64(cam.Rotation[9])}
	back := [3]float64{float64(cam.Rotation[2]), float64(cam.Rotation[6]), float64(cam.Rotation[10])}

	for name, axis := range map[string][3]float64{"right": right, "up": up, "back": back} {
		norm := math.Sqrt(axis[0]*axis[0] + axis[1]*axis[1] + axis[2]*axis[2])
		if math.Abs(norm-1.0) > 1e-5 {
			t.Fatalf("%s not unit length: %v", name, norm)
		}
	}
	dot := func(a, b [3]float64) float64 { return a[0]*b[0] + a[1]*b[1] + a[2]*b[2] }
	if math.Abs(dot(right, up)) > 1e-5 || math.Abs(dot(right, back)) > 1e-5 || math.Abs(dot(up, back)) > 1e-5 {
		t.Fatal("camera basis axes are not orthogonal")
	}

	// Determinant of [right; up; back] must be +1 (right-handed).
	det := right[0]*(up[1]*back[2]-up[2]*back[1]) -
		right[1]*(up[0]*back[2]-up[2]*back[0]) +
		right[2]*(up[0]*back[1]-up[1]*back[0])
	if math.Abs(det-1.0) > 1e-5 {
		t.Fatalf("rotation determinant: want +1, got %v", det)
	}

	// Check D3D11 depth [0, 1] for RH view space (-Z forward).
	p := cam.Projection
	projDet := float64(p[0]) * float64(p[5]) * float64(p[11]) * float64(p[14])
	if math.Abs(projDet) < 1e-6 {
		t.Fatal("projection matrix is singular")
	}
	near := max(map3dMinNear, state.distance*map3dNearScale)
	far := max(map3dMinFar, state.distance*map3dFarScale)
	ndcDepth := func(viewZ float64) float64 {
		clipZ := float64(p[10])*viewZ + float64(p[14])
		clipW := float64(p[11]) * viewZ
		return clipZ / clipW
	}
	if gotNear := ndcDepth(-near); math.Abs(gotNear) > 1e-5 {
		t.Fatalf("near plane depth: want 0, got %v", gotNear)
	}
	if gotFar := ndcDepth(-far); math.Abs(gotFar-1.0) > 1e-5 {
		t.Fatalf("far plane depth: want 1, got %v", gotFar)
	}
}

func TestMap3DRoleBitmaskAndFloors(t *testing.T) {
	if got := map3dVisibleRoles(false); got != 0x03ff {
		t.Fatalf("visible roles default: want 0x03ff, got 0x%04x", got)
	}
	if got := map3dVisibleRoles(true); got != 0x03f7 {
		t.Fatalf("visible roles hide roofs: want 0x03f7, got 0x%04x", got)
	}
	if got := map3dLOSRoles(false); got != 0x01ff {
		t.Fatalf("LOS roles default: want 0x01ff, got 0x%04x", got)
	}
	if got := map3dLOSRoles(true); got != 0x01f7 {
		t.Fatalf("LOS roles hide roofs: want 0x01f7, got 0x%04x", got)
	}
	if got := map3dRoleName(9); got != "water" {
		t.Fatalf("role 9 name: want %q, got %q", "water", got)
	}
	wantFloors := map[string]int16{
		"All": map3d.FloorAny,
		"B2":  -2,
		"B1":  -1,
		"1F":  0,
		"2F":  1,
		"3F":  2,
		"4F":  3,
	}
	for label, want := range wantFloors {
		if got := map3dFloorValue(label); got != want {
			t.Errorf("floor %q: want %d, got %d", label, want, got)
		}
	}
}

func TestMap3DCameraPanZoomOrbitGuards(t *testing.T) {
	state := newMap3DCameraState()
	state.orbit(0, 5000)
	if state.pitch != map3dMaxPitch {
		t.Fatalf("pitch max clamp: got %v", state.pitch)
	}
	state.orbit(0, -10000)
	if state.pitch != map3dMinPitch {
		t.Fatalf("pitch min clamp: got %v", state.pitch)
	}
	state.zoom(100000)
	if state.distance != map3dMinDistance {
		t.Fatalf("zoom min distance: got %v", state.distance)
	}
	state.zoom(-100000)
	if state.distance != map3dMaxDistance {
		t.Fatalf("zoom max distance: got %v", state.distance)
	}
	state.pan(10, -10)
	if state.follow {
		t.Fatal("pan must disable follow mode")
	}
}

func TestMap3DLOSFormatting(t *testing.T) {
	start := [3]float32{0, 1.6, 0}
	finish := [3]float32{3, 1.6, 4}

	if got := formatMap3DLOSResult(map3d.Job{State: 0}, start, finish, nil); got != "LOS: Clear 5.0 m" {
		t.Fatalf("clear result: got %q", got)
	}
	for role, want := range map[uint16]string{1: "LOS: Blocked 2.5 m (wall)", 5: "LOS: Blocked 2.5 m (balcony)", 8: "LOS: Blocked 2.5 m (deck)"} {
		job := map3d.Job{State: 1, Metres: 2.5, HitRole: role}
		if got := formatMap3DLOSResult(job, start, finish, nil); got != want {
			t.Errorf("blocked role %d: want %q, got %q", role, want, got)
		}
	}
	for _, tc := range []struct {
		name string
		job  map3d.Job
		err  error
	}{
		{"missing_state", map3d.Job{State: int32(map3d.ErrMissing)}, nil},
		{"invalid_state", map3d.Job{State: int32(map3d.ErrInvalid)}, nil},
		{"err_returned", map3d.Job{State: 0}, errors.New("boom")},
	} {
		if got := formatMap3DLOSResult(tc.job, start, finish, tc.err); got != map3dLOSLoadingText {
			t.Errorf("%s: want %q, got %q", tc.name, map3dLOSLoadingText, got)
		}
	}
}

func TestMap3DWorldRetryGuard(t *testing.T) {
	m := newMap3DState()
	m.worldSlug = "erangel"
	m.worldDir = "sample-pack"
	m.worldErr = "atlas missing"
	if !m.worldMatches("erangel", "sample-pack") {
		t.Fatal("worldMatches must stop retrying when worldErr is set for same slug/dir")
	}
	if m.worldMatches("miramar", "sample-pack") {
		t.Fatal("worldMatches should allow retry when slug changed")
	}
	m.closeWorld()
	if m.worldMatches("erangel", "sample-pack") {
		t.Fatal("closeWorld must clear worldSlug/worldDir so saving config re-probes")
	}
}

func TestMap3DNeighborhoodWidthHysteresisAndMaxDistance(t *testing.T) {
	if map3dMaxDistance != 8500 {
		t.Fatalf("max distance: want 8500, got %v", map3dMaxDistance)
	}
	cases := []struct {
		distance float64
		current  uint32
		want     uint32
	}{
		{220, 0, 5},
		{600, 5, 5},
		{650, 5, 7},
		{520, 7, 7},
		{450, 7, 5},
		{1500, 7, 7},
		{1700, 7, 7},
		{1900, 7, 5},
		{1700, 5, 5},
		{3500, 5, 5},
	}
	for _, tc := range cases {
		if got := map3dNeighborhoodWidth(tc.distance, tc.current); got != tc.want {
			t.Errorf("width(dist=%v, cur=%d): want %d, got %d", tc.distance, tc.current, tc.want, got)
		}
	}
}

func TestMap3DBasemapEffectsMask(t *testing.T) {
	state := newMap3DCameraState()
	if !state.basemap {
		t.Fatal("basemap should default to enabled")
	}
	if state.effectsMask()&map3d.EffectBasemap == 0 {
		t.Fatal("default effectsMask must include EffectBasemap")
	}
	state.basemap = false
	if state.effectsMask()&map3d.EffectBasemap != 0 {
		t.Fatal("disabling basemap must clear EffectBasemap")
	}
}
