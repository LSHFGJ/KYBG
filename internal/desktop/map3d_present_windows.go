//go:build windows

package desktop

import (
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"github.com/egoist/mygo/native"
)

const (
	map3dResizeDebounce       = 48 * time.Millisecond
	map3dInteractiveSSAOGrace = 120 * time.Millisecond
	map3dSharedPoolMax        = 4
)

type map3dZoneCache struct {
	valid       bool
	recordingID string
	gameTime    time.Duration
	enabled     bool
	targetY     float64
	blue        *pubgtelemetry.Circle
	safe        *pubgtelemetry.Circle
}

func (m *map3dState) shouldPrewarmView(selectedID string, canShow bool) bool {
	if m.mode == map3dModeVideo || selectedID == "" {
		return false
	}
	return m.replayLoading || m.worldLoading || canShow
}

func (m *map3dState) applyPendingResize(w, h uint32, now time.Time) (renderW, renderH uint32, waitResize bool) {
	var doResize bool
	renderW, renderH, doResize, waitResize = m.pendingResizeTarget(w, h, now)
	if !doResize {
		return renderW, renderH, waitResize
	}
	if m.view.Resize(renderW, renderH) == nil {
		m.pixelW, m.pixelH, m.hasSentCam = renderW, renderH, false
		return renderW, renderH, waitResize
	}
	if m.pixelW > 0 && m.pixelH > 0 {
		return m.pixelW, m.pixelH, waitResize
	}
	return renderW, renderH, waitResize
}

func (m *map3dState) clearSharedPool() {
	clear(m.sharedPool)
	m.sharedPool = nil
	m.sharedW, m.sharedH = 0, 0
}

func (m *map3dState) lookupOrShareTexture(info map3d.Shared, share func(uintptr) *native.SharedTexture) *native.SharedTexture {
	dimChanged := info.Width != m.sharedW || info.Height != m.sharedH
	if dimChanged || len(m.sharedPool) >= map3dSharedPoolMax {
		if _, hit := m.sharedPool[info.Generation]; dimChanged || !hit {
			clear(m.sharedPool)
			m.sharedW, m.sharedH = info.Width, info.Height
		}
	}
	if tex := m.sharedPool[info.Generation]; tex != nil {
		return tex
	}
	tex := share(uintptr(info.Handle))
	if m.sharedPool == nil {
		m.sharedPool = make(map[uint64]*native.SharedTexture, 2)
	}
	if tex != nil {
		m.sharedPool[info.Generation] = tex
	}
	return tex
}

func (m *map3dState) pendingResizeTarget(w, h uint32, now time.Time) (targetW, targetH uint32, doResize, wait bool) {
	if m.pixelW == 0 || m.pixelH == 0 {
		m.resizePending = false
		return w, h, true, false
	}
	if w == m.pixelW && h == m.pixelH {
		m.resizePending = false
		return w, h, false, false
	}
	if !m.resizePending || m.resizeW != w || m.resizeH != h {
		m.resizePending = true
		m.resizeW, m.resizeH, m.resizeAt = w, h, now
		return m.pixelW, m.pixelH, false, true
	}
	if now.Sub(m.resizeAt) < map3dResizeDebounce {
		return m.pixelW, m.pixelH, false, true
	}
	m.resizePending = false
	return w, h, true, false
}

func (m *map3dState) cachedZones(at time.Duration) (*pubgtelemetry.Circle, *pubgtelemetry.Circle) {
	if !m.zonesEnabled || m.loaded == nil || m.loaded.replay == nil {
		return nil, nil
	}
	recID := m.loaded.recordingID
	targetY := m.camera.target[1]
	c := &m.zoneCache
	if c.valid && c.recordingID == recID && c.gameTime == at && c.enabled == m.zonesEnabled && c.targetY == targetY {
		return c.blue, c.safe
	}
	blue, safe := sampleMap3DZones(m.loaded.replay.Zones, m.loaded.replay.Match.Start.Add(at))
	*c = map3dZoneCache{
		valid: true, recordingID: recID, gameTime: at,
		enabled: m.zonesEnabled, targetY: targetY,
		blue: blue, safe: safe,
	}
	return blue, safe
}

func (m *map3dState) markScrollInteractive(now time.Time) {
	m.ssaoSettleAt = now.Add(map3dInteractiveSSAOGrace)
}

func (m *map3dState) isInteractiveSSAO(now time.Time) bool {
	return m.drag != map3dDragNone || (!m.ssaoSettleAt.IsZero() && now.Before(m.ssaoSettleAt))
}

func (m *map3dState) needsSSAOSettleTick(now time.Time) bool {
	return m.camera.ssao && m.drag == map3dDragNone && !m.ssaoSettleAt.IsZero() && now.Before(m.ssaoSettleAt)
}

func (m *map3dState) cameraUnchanged(w, h uint32, suppressSSAO bool) bool {
	if !m.hasSentCam || m.lastCamInteractive != suppressSSAO {
		return false
	}
	return m.lastCamGen == m.camera.generation && m.lastCamW == w && m.lastCamH == h
}

func (m *map3dState) syncOverlay(gameTime time.Duration) {
	overlay := buildMap3DOverlay(m, gameTime)
	if !m.hasSentOverlay || overlay != m.lastSentOverlay {
		if m.view.SetOverlay(overlay) == nil {
			m.hasSentOverlay = true
			m.lastSentOverlay = overlay
		}
	}
	if us := gameTime.Microseconds(); !m.hasSeek || m.lastSeekUs != us {
		if m.view.SeekMatchUs(us) == nil {
			m.hasSeek, m.lastSeekUs = true, us
		}
	}
}

func (m *map3dState) syncCamera(w, h uint32, now time.Time) {
	suppressSSAO := m.camera.ssao && m.isInteractiveSSAO(now)
	if m.cameraUnchanged(w, h, suppressSSAO) {
		return
	}
	if m.hasSentCam && m.lastCamInteractive != suppressSSAO {
		m.camera.bump()
	}
	if m.view.SetCamera(m.camera.buildCameraInteractive(w, h, suppressSSAO)) == nil {
		m.hasSentCam = true
		m.lastCamGen = m.camera.generation
		m.lastCamW, m.lastCamH = w, h
		m.lastCamInteractive = suppressSSAO
	}
}
