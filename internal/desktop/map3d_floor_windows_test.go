//go:build windows

package desktop

import (
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

func TestAutoFloorAndTheme(t *testing.T) {
	for _, tc := range []struct {
		down, up map3d.Job
		want     int16
	}{
		{map3d.Job{State: 1, HitFloor: 2}, map3d.Job{}, 2},
		{map3d.Job{State: 1, HitFloor: map3d.FloorUnlevelled}, map3d.Job{State: 1, HitRole: 2, HitFloor: 1, Metres: 3.1}, 0},
		{map3d.Job{State: 1, HitFloor: map3d.FloorUnlevelled}, map3d.Job{State: 1, HitRole: 3, HitFloor: map3d.FloorUnlevelled, Metres: 3.4}, 0},
		{map3d.Job{State: 1, HitFloor: map3d.FloorUnlevelled}, map3d.Job{State: 1, HitRole: 1, HitFloor: 0, Metres: 15.0}, map3d.FloorAny},
		{map3d.Job{}, map3d.Job{}, map3d.FloorAny},
	} {
		if got := resolveAutoFloor(tc.down, tc.up); got != tc.want {
			t.Fatalf("want %d, got %d", tc.want, got)
		}
	}
	probe := map3dFloorProbe{hasResult: true, worldGen: 3, at: time.Now(), point: [3]float32{10, 5, 20}}
	if !probe.fresh(3, [3]float32{10.1, 5, 20.1}) || probe.fresh(4, [3]float32{10.1, 5, 20.1}) {
		t.Fatal("probe.fresh mismatch for worldGen or nearby point")
	}
	errProbe := map3dFloorProbe{hasResult: false, worldGen: 3, at: time.Now(), point: [3]float32{10, 5, 20}}
	if !errProbe.fresh(3, [3]float32{99, 5, 99}) {
		t.Fatal("expected !hasResult probe to throttle within 100ms")
	}
	errProbe.at = time.Time{}
	if errProbe.fresh(3, [3]float32{10, 5, 20}) {
		t.Fatal("expected !hasResult probe with zero time to retry immediately")
	}
	c := newMap3DCameraState()
	c.floorLabel = "Auto"
	c.autoFloor = 2
	c.theme = map3d.ThemeSnow
	camera := c.buildCamera(100, 100)
	if camera.VisibleFloor != 2 || camera.Effects&map3d.ThemeMask != map3d.ThemeSnow<<map3d.ThemeShift || map3dReadyText(c) != "3D ready · Auto 3F" {
		t.Fatal(camera, map3dReadyText(c))
	}
}
