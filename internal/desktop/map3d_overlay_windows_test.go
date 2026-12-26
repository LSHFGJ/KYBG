//go:build windows

package desktop

import (
	"math"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

func TestMap3DOverlayZonesAndLOS(t *testing.T) {
	now := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	zones := []pubgtelemetry.ZoneSnapshot{{At: now, SafetyZone: &pubgtelemetry.Circle{Center: pubgtelemetry.Location{X: 100, Y: 200}, Radius: 100}, PoisonGasWarning: &pubgtelemetry.Circle{Radius: 300}}, {At: now.Add(time.Second), SafetyZone: &pubgtelemetry.Circle{Center: pubgtelemetry.Location{X: 300, Y: 400}, Radius: 300}}}
	preBlue, preSafe := sampleMap3DZones(zones, now.Add(-time.Second))
	if preBlue != nil || preSafe != nil {
		t.Fatalf("expected nil zones before first snapshot, got %v %v", preBlue, preSafe)
	}
	blue, safe := sampleMap3DZones(zones, now.Add(time.Second/2))
	if blue.Center.X != 200 || blue.Radius != 200 || safe.Radius != 300 {
		t.Fatal(blue, safe)
	}
	q := map3dLOSQuery{start: [3]float32{0, 0, 0}, finish: [3]float32{3, 4, 0}}
	ray := computeMap3DLOSRay(q, map3d.Job{State: 1, Metres: 2.5}, nil)
	if !ray.valid || !ray.blocked || ray.end != [3]float32{1.5, 2, 0} {
		t.Fatal(ray)
	}
	q.finish = q.start
	if got := computeMap3DLOSRay(q, map3d.Job{State: 1}, nil); got.end != q.start {
		t.Fatal(got)
	}
}

func TestNearestOtherSampleTeamPriority(t *testing.T) {
	now := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	selfPos := [3]float32{0, 0, 0}
	mkTrack := func(x float64) []pubgtelemetry.Position {
		return []pubgtelemetry.Position{{At: now, Alive: true, Location: pubgtelemetry.Location{X: x * 100}}}
	}
	r := pubgtelemetry.Replay{
		Match:  pubgtelemetry.Match{Start: now, End: now.Add(time.Minute), Players: []pubgtelemetry.Player{{ID: "self"}, {ID: "mate"}, {ID: "enemy"}}},
		Teams:  map[string]int{"self": 5, "mate": 5, "enemy": 9},
		Tracks: map[string][]pubgtelemetry.Position{"self": mkTrack(0), "mate": mkTrack(10), "enemy": mkTrack(50)},
	}
	loaded := &map3dLoadedReplay{replay: &r, sampler: map3d.NewSampler(r), playerID: "self"}
	if gotID, _, ok := nearestOtherSample(loaded, 0, selfPos); !ok || gotID != "enemy" {
		t.Fatalf("expected enemy over teammate, got %q ok=%v", gotID, ok)
	}
	rOnlyMate := pubgtelemetry.Replay{
		Match:  pubgtelemetry.Match{Start: now, End: now.Add(time.Minute), Players: []pubgtelemetry.Player{{ID: "self"}, {ID: "mate"}}},
		Teams:  map[string]int{"self": 5, "mate": 5},
		Tracks: map[string][]pubgtelemetry.Position{"self": mkTrack(0), "mate": mkTrack(10)},
	}
	loadedMate := &map3dLoadedReplay{replay: &rOnlyMate, sampler: map3d.NewSampler(rOnlyMate), playerID: "self"}
	if gotID, _, ok := nearestOtherSample(loadedMate, 0, selfPos); !ok || gotID != "mate" {
		t.Fatalf("expected fallback to teammate when no enemy, got %q ok=%v", gotID, ok)
	}
}

func TestBuildMap3DOverlayGuardsInvalidCircles(t *testing.T) {
	now := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	m := newMap3DState()
	m.zonesEnabled = true
	m.losEnabled = true
	m.losRay = map3dLOSRay{valid: true, blocked: false, start: [3]float32{1, 2, 3}, end: [3]float32{4, 5, 6}}
	m.loaded = &map3dLoadedReplay{
		replay: &pubgtelemetry.Replay{
			Match: pubgtelemetry.Match{Start: now},
			Zones: []pubgtelemetry.ZoneSnapshot{{
				At:               now,
				SafetyZone:       &pubgtelemetry.Circle{Radius: 0},
				PoisonGasWarning: &pubgtelemetry.Circle{Radius: math.NaN()},
			}},
		},
	}
	got := buildMap3DOverlay(&m, 0)
	if got.Flags&map3d.OverlayBlueZone != 0 || got.Flags&map3d.OverlaySafeZone != 0 {
		t.Fatalf("expected invalid circles omitted, got flags=0x%x", got.Flags)
	}
	if got.Flags&map3d.OverlayLOSClear == 0 {
		t.Fatalf("expected LOS ray preserved when zone circles invalid, got flags=0x%x", got.Flags)
	}
}

func TestMap3DLOSUsesDisplayedSegment(t *testing.T) {
	q := map3dLOSQuery{
		start: [3]float32{20, -1, 10}, finish: [3]float32{9, 4, 12},
		roles: map3dLOSRoles(true), floor: -1,
	}
	ray := q.job()
	if ray.Roles != q.roles || ray.Roles&map3d.RoleWater != 0 || ray.Floor != q.floor {
		t.Fatal(ray)
	}
	for _, end := range [][2][3]float32{{q.start, ray.Start}, {q.finish, ray.Finish}} {
		want, got := end[0], end[1]
		got[1] += 1.4 // Segment::eyes in the native v1 API.
		if distSq3D(want, got) > 1e-10 {
			t.Fatalf("displayed %v, queried %v", want, got)
		}
	}
}

func TestMap3DCacheAndLOSPreThrottle(t *testing.T) {
	m := newMap3DState()
	m.worldGen = 2
	m.losGen = 2
	m.losRoles = map3d.RoleSolids
	m.losFloor = map3d.FloorAny
	m.losLastTime = time.Second

	if m.canProbeLOS(time.Second+40*time.Millisecond, map3d.RoleSolids, map3d.FloorAny) {
		t.Fatal("expected LOS throttled within 50ms")
	}
	if !m.canProbeLOS(time.Second+50*time.Millisecond, map3d.RoleSolids, map3d.FloorAny) {
		t.Fatal("expected LOS allowed at 50ms")
	}
	if !m.canProbeLOS(time.Second+10*time.Millisecond, map3d.RoleSolids, 1) {
		t.Fatal("expected LOS allowed on floor change")
	}
	m.losInFlight = true
	if m.canProbeLOS(time.Second+5*time.Second, map3d.RoleSolids, 2) {
		t.Fatal("expected LOS skipped while in-flight")
	}

	now := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	m.zonesEnabled = true
	m.loaded = &map3dLoadedReplay{
		recordingID: "rec-1",
		replay: &pubgtelemetry.Replay{
			Match: pubgtelemetry.Match{Start: now},
			Zones: []pubgtelemetry.ZoneSnapshot{{At: now, SafetyZone: &pubgtelemetry.Circle{Radius: 500}}},
		},
	}
	b1, _ := m.cachedZones(0)
	b2, _ := m.cachedZones(0)
	if b1 == nil || b1 != b2 {
		t.Fatalf("expected cached safety zone pointer reuse, got %p vs %p", b1, b2)
	}
	m.camera.target[1] = 10
	m.cachedZones(0)
	if m.zoneCache.targetY != 10 {
		t.Fatalf("expected cache updated for new targetY, got %v", m.zoneCache.targetY)
	}
}
