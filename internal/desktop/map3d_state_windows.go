//go:build windows

package desktop

import (
	"context"
	"math"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/egoist/mygo/native"
	"github.com/egoist/mygo/ui"
)

const (
	map3dModeVideo = iota
	map3dModeMap
	map3dModeSplit
)

type map3dDragMode uint8

const (
	map3dDragNone map3dDragMode = iota
	map3dDragOrbit
	map3dDragPan
)

type map3dState struct {
	mode               int
	prevMode           int
	boundsPrimed       bool
	camera             map3dCameraState
	clock              map3dIndependentClock
	floorSelectOpen    bool
	texture            *native.Texture
	sharedPool         map[uint64]*native.SharedTexture
	sharedW            uint32
	sharedH            uint32
	pixelW             uint32
	pixelH             uint32
	resizePending      bool
	resizeW            uint32
	resizeH            uint32
	resizeAt           time.Time
	hasSentCam         bool
	lastCamGen         uint64
	lastCamW           uint32
	lastCamH           uint32
	lastCamInteractive bool
	ssaoSettleAt       time.Time
	hasSentOverlay     bool
	lastSentOverlay    map3d.Overlay
	zoneCache          map3dZoneCache
	drag               map3dDragMode
	lastX              float32
	lastY              float32
	view               *map3d.View
	viewFailed         bool
	worldBound         bool
	tracksAppended     bool
	hasSeek            bool
	lastSeekUs         int64

	replayCancel  context.CancelFunc
	replayGen     uint64
	replayLoading bool
	replayLoadID  string
	replayErr     string
	browsingJSON  bool
	loaded        *map3dLoadedReplay

	worldCancel  context.CancelFunc
	worldGen     uint64
	worldLoading bool
	worldSlug    string
	worldDir     string
	worldErr     string
	atlas        *map3d.Atlas
	world        *map3d.World
	packProbe    map3dPackProbe
	packProbeKey string
	hasPackProbe bool

	nbInFlight  bool
	nbHasCell   bool
	nbLastCell  map3d.Cell
	nbLastWidth uint32
	nbWorldGen  uint64

	zonesEnabled bool
	fullTrail    bool
	losRay       map3dLOSRay
	floorProbe   map3dFloorProbe
	losEnabled   bool
	losInFlight  bool
	losText      string
	losGen       uint64
	losLastTime  time.Duration
	losTargetID  string
	losRoles     uint16
	losFloor     int16
}

func newMap3DState() map3dState {
	return map3dState{camera: newMap3DCameraState(), zonesEnabled: true}
}

func (m *map3dState) cancelReplay() {
	if m.replayCancel != nil {
		m.replayCancel()
		m.replayCancel = nil
	}
}

func (m *map3dState) cachedPackProbe(packDir string) map3dPackProbe {
	if m.hasPackProbe && m.packProbeKey == packDir {
		return m.packProbe
	}
	probe := probeMap3DPack(packDir)
	m.packProbe, m.packProbeKey, m.hasPackProbe = probe, packDir, true
	return probe
}

func (m *map3dState) invalidatePackProbe() {
	m.hasPackProbe, m.packProbeKey = false, ""
}

func (m *map3dState) closeWorld() {
	if m.worldCancel != nil {
		m.worldCancel()
		m.worldCancel = nil
	}
	if old := m.world; old != nil {
		m.world = nil
		go func(w *map3d.World) { _ = w.Close() }(old)
	}
	m.atlas = nil
	m.worldSlug = ""
	m.worldDir = ""
	m.worldBound = false
	m.worldLoading = false
	m.nbInFlight = false
	m.nbHasCell = false
	m.nbLastWidth = 0
	m.losInFlight = false
	m.losRay = map3dLOSRay{}
	m.floorProbe = map3dFloorProbe{}
	m.camera.autoFloor = map3d.FloorAny
}

func (m *map3dState) resetViewForReload() {
	if m.texture != nil {
		m.texture.Clear()
	}
	m.clearSharedPool()
	m.pixelW, m.pixelH = 0, 0
	m.resizePending, m.resizeW, m.resizeH, m.resizeAt = false, 0, 0, time.Time{}
	m.hasSentCam, m.lastCamInteractive, m.ssaoSettleAt = false, false, time.Time{}
	m.hasSentOverlay = false
	m.zoneCache = map3dZoneCache{}
	m.drag = map3dDragNone
	if m.view != nil {
		_ = m.view.Close()
		m.view = nil
	}
	m.worldBound = false
	m.tracksAppended = false
	m.hasSeek = false
	m.viewFailed = false
}

func (m *map3dState) resetTracksForReload() {
	if m.view != nil && m.view.ClearTracks() == nil {
		m.tracksAppended = false
		m.hasSeek = false
		m.hasSentOverlay = false
		m.zoneCache = map3dZoneCache{}
		m.drag = map3dDragNone
		return
	}
	m.resetViewForReload()
}

func (m *map3dState) close() {
	m.cancelReplay()
	m.replayLoading = false
	m.replayLoadID = ""
	m.loaded = nil
	m.resetViewForReload()
	m.closeWorld()
	m.clock.reset()
	m.losText = ""
}

func (m *map3dState) onRecordingChanged() {
	m.cancelReplay()
	m.replayLoading = false
	m.replayLoadID = ""
	m.replayErr = ""
	m.loaded = nil
	m.resetTracksForReload()
	m.worldErr = ""
	m.losRay = map3dLOSRay{}
	m.floorProbe = map3dFloorProbe{}
	m.clock.reset()
	m.losText = ""
	m.losGen = 0
}

func (a *app) handleMap3DPointer(ev ui.PointerEvent, scale float32) {
	m := &a.review.map3d
	switch ev.Kind {
	case ui.PointerPress:
		switch ev.Button {
		case 0:
			m.drag = map3dDragOrbit
		case 1, 2:
			m.drag = map3dDragPan
		default:
			m.drag = map3dDragNone
		}
		m.lastX, m.lastY = ev.X, ev.Y
	case ui.PointerMove:
		a.moveMap3DDrag(ev.X, ev.Y, scale)
	case ui.PointerRelease, ui.PointerCancel:
		wasDragging := m.drag != map3dDragNone
		m.drag = map3dDragNone
		if wasDragging && m.camera.ssao {
			a.notifyMap3DFrame()
		}
	}
}

func (a *app) moveMap3DDrag(x, y, scale float32) {
	m := &a.review.map3d
	if m.drag == map3dDragNone {
		return
	}
	if scale <= 0 {
		scale = 1
	}
	dx := int(math.Round(float64((x - m.lastX) * scale)))
	dy := int(math.Round(float64((y - m.lastY) * scale)))
	if dx == 0 && dy == 0 {
		return
	}
	if dx != 0 {
		m.lastX = x
	}
	if dy != 0 {
		m.lastY = y
	}
	wasFollow := m.camera.follow
	if m.drag == map3dDragOrbit {
		m.camera.orbit(dx, dy)
	} else {
		m.camera.pan(dx, dy)
	}
	if wasFollow && !m.camera.follow {
		a.notifyMap3D()
		return
	}
	a.notifyMap3DFrame()
}

func (a *app) handleMap3DScroll(ev ui.ScrollEvent) bool {
	if ev.DY == 0 {
		return true
	}
	m := &a.review.map3d
	m.camera.zoomScroll(ev.DY)
	m.markScrollInteractive(time.Now())
	a.notifyMap3DFrame()
	return true
}

func map3dPixelSize(bounds ui.Rect, scale float32) (uint32, uint32) {
	if bounds.W <= 0 || bounds.H <= 0 || scale <= 0 {
		return 0, 0
	}
	w := math.Round(float64(bounds.W * scale))
	h := math.Round(float64(bounds.H * scale))
	if w <= 0 || h <= 0 {
		return 0, 0
	}
	return uint32(w), uint32(h)
}

func updateMap3DFollow(m *map3dState, gameTime time.Duration) {
	if !m.camera.follow || m.loaded == nil || m.loaded.sampler == nil || m.loaded.playerID == "" {
		return
	}
	if sample, ok := m.loaded.sampler.Sample(m.loaded.playerID, gameTime); ok {
		m.camera.setTarget(float3Target(sample.World))
	}
}
