//go:build windows

package desktop

import (
	"context"
	"fmt"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/egoist/mygo"
)

type map3dFloorProbe struct {
	inFlight  bool
	hasResult bool
	worldGen  uint64
	at        time.Time
	point     [3]float32
}

func (p map3dFloorProbe) fresh(worldGen uint64, point [3]float32) bool {
	if p.worldGen != worldGen {
		return false
	}
	if !p.hasResult {
		return time.Since(p.at) < 100*time.Millisecond
	}
	return distSq3D(point, p.point) <= 0.25 || time.Since(p.at) < 100*time.Millisecond
}

func leveledFloor(floor int16) bool {
	return floor != map3d.FloorAny && floor != map3d.FloorUnlevelled
}

func resolveAutoFloor(down, up map3d.Job) int16 {
	if down.State == 1 && leveledFloor(down.HitFloor) {
		return down.HitFloor
	}
	if up.State != 1 || up.Metres > 8.0 {
		return map3d.FloorAny
	}
	if up.HitRole == 2 && leveledFloor(up.HitFloor) && up.HitFloor > 0 {
		return up.HitFloor - 1
	}
	if leveledFloor(up.HitFloor) {
		return up.HitFloor
	}
	return 0
}

func (c *map3dCameraState) visibleFloor() int16 {
	if c.floorLabel == "Auto" {
		return c.autoFloor
	}
	return map3dFloorValue(c.floorLabel)
}

func map3dReadyText(c map3dCameraState) string {
	if c.floorLabel != "Auto" || c.autoFloor == map3d.FloorAny {
		return "3D ready"
	}
	for label, floor := range map3dFloorByLabel {
		if floor == c.autoFloor {
			return "3D ready · Auto " + label
		}
	}
	return fmt.Sprintf("3D ready · Auto %d", c.autoFloor)
}

func (a *app) maybeUpdateMap3DAutoFloor(gameTime time.Duration) {
	m := &a.review.map3d
	if m.camera.floorLabel != "Auto" || m.world == nil || m.loaded == nil || m.loaded.sampler == nil || m.floorProbe.inFlight {
		return
	}
	sample, ok := m.loaded.sampler.Sample(m.loaded.playerID, gameTime)
	if !ok {
		m.floorProbe = map3dFloorProbe{}
		if m.camera.autoFloor != map3d.FloorAny {
			m.camera.autoFloor = map3d.FloorAny
			m.camera.bump()
		}
		return
	}
	point := sample.World
	if m.floorProbe.fresh(m.worldGen, point) {
		return
	}
	m.floorProbe = map3dFloorProbe{inFlight: true, worldGen: m.worldGen, at: time.Now(), point: point}
	world, gen, ctx := m.world, m.worldGen, a.review.ctx
	go a.probeMap3DFloor(point, map3dFloorQuery{world: world, gen: gen, ctx: ctx})
}

type map3dFloorQuery struct {
	world *map3d.World
	gen   uint64
	ctx   context.Context
}

func (a *app) probeMap3DFloor(point [3]float32, q map3dFloorQuery) {
	jobs := map3d.FloorProbes(point)
	err := q.world.QueryRayWorld(jobs)
	mygo.RunOnMain(func() {
		state := &a.review.map3d
		if a.closed || q.ctx.Err() != nil || state.worldGen != q.gen {
			return
		}
		state.floorProbe.inFlight = false
		if err == nil && jobs[0].Ray.State >= 0 && jobs[1].Ray.State >= 0 {
			state.floorProbe.hasResult = true
			state.floorProbe.worldGen = q.gen
		}
		floor := int16(map3d.FloorAny)
		if err == nil {
			floor = resolveAutoFloor(jobs[0].Ray, jobs[1].Ray)
		}
		if state.camera.autoFloor != floor {
			state.camera.autoFloor = floor
			state.camera.bump()
			a.window.Invalidate()
		}
	})
}
