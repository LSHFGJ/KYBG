//go:build windows

package desktop

import (
	"context"
	"fmt"
	"math"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/egoist/mygo"
)

const (
	map3dWorldBudgetBytes = 256 << 20
	map3dEyeHeightMetres  = 1.6
	map3dLOSInterval      = 50 * time.Millisecond
)

type map3dLOSQuery struct {
	world       *map3d.World
	worldGen    uint64
	start       [3]float32
	finish      [3]float32
	roles       uint16
	floor       int16
	gameTime    time.Duration
	targetID    string
	recordingID string
}

func (a *app) ensureMap3DWorld() {
	m := &a.review.map3d
	if m.mode == map3dModeVideo || a.review.selected.ID == "" {
		return
	}
	mapName := a.activeMap3DName()
	if mapName == "" {
		return
	}
	mInfo, ok := map3d.LookupMap(mapName)
	if !ok {
		m.worldErr = map3dUnsupportedMapText
		return
	}
	probe := probeMap3DPack(a.map3dCfg.PackDir)
	m.packProbe = probe
	if !probe.Valid {
		m.closeWorld()
		m.worldErr = map3dAtlasMissingText
		return
	}
	if m.worldMatches(mInfo.Slug, probe.Dir) {
		return
	}
	a.startMap3DWorldWorker(probe.Dir, mInfo.Slug, m.camera.target)
}

func (m *map3dState) worldMatches(slug, dir string) bool {
	if m.worldSlug != slug || m.worldDir != dir {
		return false
	}
	if m.world != nil {
		m.worldErr = ""
		return true
	}
	return m.worldLoading || m.worldErr != ""
}

func (a *app) activeMap3DName() string {
	m := &a.review.map3d
	if m.loaded != nil && m.loaded.mapName != "" {
		return m.loaded.mapName
	}
	return a.review.selected.Map
}

func (a *app) startMap3DWorldWorker(packDir, slug string, focusTarget [3]float64) {
	m := &a.review.map3d
	m.closeWorld()
	ctx, cancel := context.WithCancel(a.review.ctx)
	m.worldCancel = cancel
	m.worldGen++
	gen := m.worldGen
	m.worldLoading = true
	m.worldSlug = slug
	m.worldDir = packDir
	m.worldErr = ""

	go func() {
		atlas, err := map3d.DiscoverAtlas(packDir, slug, "")
		if err != nil {
			a.finishMap3DWorldError(ctx, gen, err)
			return
		}
		world, err := map3d.OpenWorld(atlas, map3dWorldBudgetBytes)
		if err != nil {
			a.finishMap3DWorldError(ctx, gen, err)
			return
		}
		focus := map3d.Focus{East: float32(focusTarget[0]), South: float32(focusTarget[2]), Width: 3}
		_, _ = world.Neighborhood(&focus)
		a.finishMap3DWorldSuccess(ctx, gen, atlas, world)
	}()
}

func (a *app) finishMap3DWorldError(ctx context.Context, gen uint64, err error) {
	mygo.RunOnMain(func() {
		m := &a.review.map3d
		if a.closed || ctx.Err() != nil || m.worldGen != gen {
			return
		}
		m.worldLoading = false
		m.worldErr = err.Error()
		a.window.Invalidate()
	})
}

func (a *app) finishMap3DWorldSuccess(ctx context.Context, gen uint64, atlas *map3d.Atlas, world *map3d.World) {
	mygo.RunOnMain(func() {
		m := &a.review.map3d
		if a.closed || ctx.Err() != nil || m.worldGen != gen {
			_ = world.Close()
			return
		}
		m.worldLoading = false
		m.worldErr = ""
		m.atlas = atlas
		m.world = world
		m.worldBound = false
		m.nbHasCell = false
		m.losGen = 0
		if m.camera.target == ([3]float64{}) && m.loaded == nil {
			m.camera.reset(initialReplayTarget(nil, atlas))
		}
		a.window.Invalidate()
	})
}

func (a *app) maybeUpdateMap3DNeighborhood() {
	m := &a.review.map3d
	if m.world == nil || m.atlas == nil || m.nbInFlight {
		return
	}
	east, south := m.camera.target[0], m.camera.target[2]
	cell, ok := m.atlas.Map.CellAt(east, south)
	if !ok {
		return
	}
	if m.nbHasCell && m.nbLastCell == cell && m.nbWorldGen == m.worldGen {
		return
	}
	m.nbInFlight = true
	gen, world, ctx := m.worldGen, m.world, a.review.ctx
	focus := map3d.Focus{East: float32(east), South: float32(south), Width: 3}
	go func() {
		_, err := world.Neighborhood(&focus)
		mygo.RunOnMain(func() {
			a.finishMap3DNeighborhood(ctx, gen, cell, err)
		})
	}()
}

func (a *app) finishMap3DNeighborhood(ctx context.Context, gen uint64, cell map3d.Cell, err error) {
	state := &a.review.map3d
	state.nbInFlight = false
	if a.closed || ctx.Err() != nil || state.worldGen != gen {
		return
	}
	state.nbLastCell = cell
	state.nbHasCell = true
	state.nbWorldGen = gen
	if err == nil {
		a.window.Invalidate()
	}
}

func (a *app) maybeUpdateMap3DLOS(gameTime time.Duration) {
	m := &a.review.map3d
	if !m.losEnabled || m.world == nil || m.loaded == nil || m.loaded.sampler == nil {
		return
	}
	if m.loaded.playerID == "" {
		m.losText = map3dLOSNoSampleText
		return
	}
	self, ok := m.loaded.sampler.Sample(m.loaded.playerID, gameTime)
	if !ok {
		m.losText = map3dLOSNoSampleText
		return
	}
	otherID, other, found := nearestOtherSample(m.loaded, gameTime, self.World)
	if !found {
		m.losText = map3dLOSNoTargetText
		return
	}
	roles := map3dVisibleRoles(m.camera.hideRoofs)
	floor := map3dFloorValue(m.camera.floorLabel)
	if !m.shouldDispatchLOS(gameTime, otherID, roles, floor) {
		return
	}
	a.dispatchMap3DLOS(map3dLOSQuery{
		world: m.world, worldGen: m.worldGen,
		start:       [3]float32{self.World[0], self.World[1] + map3dEyeHeightMetres, self.World[2]},
		finish:      [3]float32{other.World[0], other.World[1] + map3dEyeHeightMetres, other.World[2]},
		roles:       roles,
		floor:       floor,
		gameTime:    gameTime,
		targetID:    otherID,
		recordingID: m.loaded.recordingID,
	})
}

func (m *map3dState) shouldDispatchLOS(gameTime time.Duration, targetID string, roles uint16, floor int16) bool {
	if m.losInFlight {
		return false
	}
	if m.losGen != m.worldGen || m.losTargetID != targetID || m.losRoles != roles || m.losFloor != floor {
		return true
	}
	delta := gameTime - m.losLastTime
	if delta < 0 {
		delta = -delta
	}
	return delta >= map3dLOSInterval
}

func (a *app) dispatchMap3DLOS(q map3dLOSQuery) {
	m := &a.review.map3d
	m.losInFlight = true
	ctx := a.review.ctx
	go func() {
		jobs := []map3d.WorldJob{{Ray: map3d.Job{Start: q.start, Finish: q.finish, Roles: q.roles, Floor: q.floor}}}
		err := q.world.QueryRayWorld(jobs)
		text := formatMap3DLOSResult(jobs[0].Ray, q.start, q.finish, err)
		mygo.RunOnMain(func() {
			state := &a.review.map3d
			state.losInFlight = false
			if a.closed || ctx.Err() != nil || state.worldGen != q.worldGen {
				return
			}
			state.losText = text
			state.losGen = q.worldGen
			state.losLastTime = q.gameTime
			state.losTargetID = q.targetID
			state.losRoles = q.roles
			state.losFloor = q.floor
			a.window.Invalidate()
		})
	}()
}

func nearestOtherSample(loaded *map3dLoadedReplay, gameTime time.Duration, self [3]float32) (string, map3d.Sample, bool) {
	bestDistSq := math.Inf(1)
	var bestID string
	var bestSample map3d.Sample
	for _, p := range loaded.replay.Match.Players {
		if p.ID == "" || p.ID == loaded.playerID {
			continue
		}
		sample, ok := loaded.sampler.Sample(p.ID, gameTime)
		if !ok {
			continue
		}
		d2 := distSq3D(self, sample.World)
		if d2 < bestDistSq {
			bestDistSq = d2
			bestID = p.ID
			bestSample = sample
		}
	}
	return bestID, bestSample, bestID != ""
}

func distSq3D(a, b [3]float32) float64 {
	dx := float64(a[0]) - float64(b[0])
	dy := float64(a[1]) - float64(b[1])
	dz := float64(a[2]) - float64(b[2])
	return dx*dx + dy*dy + dz*dz
}

func formatMap3DLOSResult(ray map3d.Job, start, finish [3]float32, err error) string {
	if err != nil || ray.State < 0 {
		return map3dLOSLoadingText
	}
	if ray.State == 1 {
		return fmt.Sprintf("%s%.1f m (%s)", map3dLOSBlockedPrefix, ray.Metres, map3dRoleName(ray.HitRole))
	}
	dist := math.Sqrt(distSq3D(start, finish))
	return fmt.Sprintf("%s%.1f m", map3dLOSClearPrefix, dist)
}
