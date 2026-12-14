//go:build windows

package desktop

import (
	"fmt"
	"math"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"github.com/egoist/mygo/ui"
)

type map3dLOSRay struct {
	valid, blocked bool
	start, end     [3]float32
}

func computeMap3DLOSRay(q map3dLOSQuery, ray map3d.Job, err error) map3dLOSRay {
	if err != nil || ray.State < 0 {
		return map3dLOSRay{}
	}
	result := map3dLOSRay{valid: true, blocked: ray.State == 1, start: q.start, end: q.finish}
	if !result.blocked {
		return result
	}
	length := math.Sqrt(distSq3D(q.start, q.finish))
	result.end = q.start
	if length == 0 {
		return result
	}
	for i := range result.end {
		result.end[i] += float32(float64(q.finish[i]-q.start[i]) * float64(ray.Metres) / length)
	}
	return result
}

func sampleMap3DZones(zones []pubgtelemetry.ZoneSnapshot, at time.Time) (*pubgtelemetry.Circle, *pubgtelemetry.Circle) {
	var before, after *pubgtelemetry.ZoneSnapshot
	var safe *pubgtelemetry.Circle
	for i := range zones {
		z := &zones[i]
		if !z.At.After(at) {
			if z.SafetyZone != nil {
				before = z
			}
			if z.PoisonGasWarning != nil {
				safe = z.PoisonGasWarning
			}
		} else if after == nil && z.SafetyZone != nil {
			after = z
		}
	}
	return interpolateSafetyZone(before, after, at), safe
}

func interpolateSafetyZone(before, after *pubgtelemetry.ZoneSnapshot, at time.Time) *pubgtelemetry.Circle {
	if before == nil {
		return nil
	}
	if after == nil || !after.At.After(before.At) {
		return before.SafetyZone
	}
	f := float64(at.Sub(before.At)) / float64(after.At.Sub(before.At))
	a, b := before.SafetyZone, after.SafetyZone
	return &pubgtelemetry.Circle{
		Center: pubgtelemetry.Location{
			X: a.Center.X + (b.Center.X-a.Center.X)*f,
			Y: a.Center.Y + (b.Center.Y-a.Center.Y)*f,
			Z: a.Center.Z + (b.Center.Z-a.Center.Z)*f,
		},
		Radius: a.Radius + (b.Radius-a.Radius)*f,
	}
}

func map3dCircle(c *pubgtelemetry.Circle, height float64) [4]float32 {
	return [4]float32{float32(c.Center.X / 100), float32(height), float32(c.Center.Y / 100), float32(c.Radius / 100)}
}

func validOverlayCircle(c [4]float32) bool {
	for _, v := range c {
		if math.IsNaN(float64(v)) || math.IsInf(float64(v), 0) {
			return false
		}
	}
	return c[3] > 0
}

func validOverlayPoint(p [3]float32) bool {
	for _, v := range p {
		if math.IsNaN(float64(v)) || math.IsInf(float64(v), 0) {
			return false
		}
	}
	return true
}

func applyMap3DZoneOverlay(o *map3d.Overlay, m *map3dState, at time.Duration) {
	if !m.zonesEnabled || m.loaded == nil || m.loaded.replay == nil {
		return
	}
	blue, safe := sampleMap3DZones(m.loaded.replay.Zones, m.loaded.replay.Match.Start.Add(at))
	if blue != nil {
		if c := map3dCircle(blue, m.camera.target[1]); validOverlayCircle(c) {
			o.Flags |= map3d.OverlayBlueZone
			o.BlueZone = c
		}
	}
	if safe != nil {
		if c := map3dCircle(safe, m.camera.target[1]); validOverlayCircle(c) {
			o.Flags |= map3d.OverlaySafeZone
			o.SafeZone = c
		}
	}
}

func applyMap3DLOSOverlay(o *map3d.Overlay, m *map3dState) {
	if !m.losEnabled || !m.losRay.valid {
		return
	}
	if !validOverlayPoint(m.losRay.start) || !validOverlayPoint(m.losRay.end) {
		return
	}
	o.LOSStart, o.LOSEnd = m.losRay.start, m.losRay.end
	if m.losRay.blocked {
		o.Flags |= map3d.OverlayLOSBlocked
		return
	}
	o.Flags |= map3d.OverlayLOSClear
}

func buildMap3DOverlay(m *map3dState, at time.Duration) map3d.Overlay {
	var o map3d.Overlay
	if !m.fullTrail {
		o.TrailWindowUs = 60_000_000
	}
	applyMap3DZoneOverlay(&o, m, at)
	applyMap3DLOSOverlay(&o, m)
	return o
}

func (a *app) map3dOverlayToggles(c *ui.Context, m *map3dState) {
	if sunbeam.Checkbox(c, &m.zonesEnabled, map3dZonesLabel).Changed() {
		a.window.Invalidate()
	}
	if sunbeam.Checkbox(c, &m.fullTrail, map3dFullTrailLabel).Changed() {
		a.window.Invalidate()
	}
}

func nearestOtherSample(loaded *map3dLoadedReplay, gameTime time.Duration, self [3]float32) (string, map3d.Sample, bool) {
	selfTeam := loaded.replay.Teams[loaded.playerID]
	enemyDistSq, anyDistSq := math.Inf(1), math.Inf(1)
	var enemyID, anyID string
	var enemySample, anySample map3d.Sample
	for _, p := range loaded.replay.Match.Players {
		if p.ID == "" || p.ID == loaded.playerID {
			continue
		}
		sample, ok := loaded.sampler.Sample(p.ID, gameTime)
		if !ok {
			continue
		}
		d2 := distSq3D(self, sample.World)
		isEnemy := selfTeam <= 0 || loaded.replay.Teams[p.ID] != selfTeam
		if isEnemy && d2 < enemyDistSq {
			enemyID, enemySample, enemyDistSq = p.ID, sample, d2
		}
		if d2 < anyDistSq {
			anyID, anySample, anyDistSq = p.ID, sample, d2
		}
	}
	if enemyID != "" {
		return enemyID, enemySample, true
	}
	return anyID, anySample, anyID != ""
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
