//go:build windows

package desktop

import (
	"context"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/egoist/mygo/ui"
)

const (
	map3dModeVideo = iota
	map3dModeMap
	map3dModeSplit
)

type map3dState struct {
	mode            int
	prevMode        int
	boundsPrimed    bool
	camera          map3dCameraState
	clock           map3dIndependentClock
	floorSelect     sunbeam.SelectState
	host            map3dHWNDHost
	overlaySnapshot *ui.Bitmap
	view            *map3d.View
	viewFailed      bool
	worldBound      bool
	tracksAppended  bool
	hasSeek         bool
	lastSeekUs      int64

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

func (m *map3dState) closeWorld() {
	if m.worldCancel != nil {
		m.worldCancel()
		m.worldCancel = nil
	}
	if m.world != nil {
		_ = m.world.Close()
		m.world = nil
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
	if m.view != nil {
		_ = m.view.Close()
		m.view = nil
	}
	m.worldBound = false
	m.tracksAppended = false
	m.hasSeek = false
	m.viewFailed = false
	m.overlaySnapshot = nil
}

func (m *map3dState) close() {
	m.cancelReplay()
	m.replayLoading = false
	m.replayLoadID = ""
	m.loaded = nil
	m.resetViewForReload()
	m.host.destroy()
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
	m.resetViewForReload()
	m.closeWorld()
	m.worldSlug = ""
	m.worldDir = ""
	m.worldErr = ""
	m.clock.reset()
	m.losText = ""
	m.losGen = 0
}
