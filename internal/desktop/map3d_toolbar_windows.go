//go:build windows

package desktop

import (
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/ui"
)

const map3dFloorSelectWidth = 22 * sunbeam.SpaceUnit

func (a *app) map3dToolbar(c *ui.Context) {
	m := &a.review.map3d
	ui.Row(c).FillWidth().Wrap().AlignItems(ui.Center).Gap(reviewGap).Children(func() {
		a.map3dCameraToggles(c, m)
		a.map3dOverlayToggles(c, m)
		a.map3dFloorControl(c, m)
		a.map3dResetControl(c, m)
		a.map3dLOSControls(c, m)
		ui.Spacer(c).Grow(1)
		sunbeam.Badge(c, a.map3dStatusBadgeText())
	})
}

func (a *app) map3dCameraToggle(c *ui.Context, field *bool, label string) {
	val := *field
	if sunbeam.Checkbox(c, &val, label).Changed() {
		*field = val
		a.review.map3d.camera.bump()
		a.window.Invalidate()
	}
}

func (a *app) map3dCameraToggles(c *ui.Context, m *map3dState) {
	a.map3dCameraToggle(c, &m.camera.follow, map3dFollowLabel)
	a.map3dCameraToggle(c, &m.camera.hideRoofs, map3dHideRoofsLabel)
	a.map3dCameraToggle(c, &m.camera.creases, map3dCreasesLabel)
	a.map3dCameraToggle(c, &m.camera.ssao, map3dSSAOlabel)
	a.map3dCameraToggle(c, &m.camera.basemap, map3dBasemapLabel)
}

func (a *app) map3dFloorControl(c *ui.Context, m *map3dState) {
	prev := m.camera.floorLabel
	if m.camera.floorLabel == "" {
		m.camera.floorLabel = map3dFloorOptions[0]
	}
	sunbeam.Select(c, &m.floorSelect, &m.camera.floorLabel, map3dFloorOptions).
		MinWidth(0).Width(map3dFloorSelectWidth).Label(map3dFloorLabel)
	if m.camera.floorLabel != prev {
		m.floorProbe.hasResult = false
		m.floorProbe.at = time.Time{}
		m.camera.bump()
		a.window.Invalidate()
	}
}

func (a *app) map3dResetControl(c *ui.Context, m *map3dState) {
	if sunbeam.Button(c, map3dResetCameraLabel).Clicked() {
		m.camera.reset(initialReplayTarget(m.loaded, m.atlas))
		a.window.Invalidate()
	}
}

func (a *app) map3dLOSControls(c *ui.Context, m *map3dState) {
	los := m.losEnabled
	if sunbeam.Checkbox(c, &los, map3dLOSLabel).Changed() {
		m.losEnabled = los
		m.losGen = 0
		if !los {
			m.losText = ""
			m.losRay = map3dLOSRay{}
		}
		a.window.Invalidate()
	}
	if m.losEnabled && m.losText != "" {
		sunbeam.Badge(c, m.losText)
	}
}

func (a *app) map3dStatusBadgeText() string {
	m := &a.review.map3d
	name := a.activeMap3DName()
	prefix := ""
	if name != "" {
		prefix = reviewMapName(name) + " · "
	}
	switch {
	case a.review.selected.ID == "":
		return map3dChooseRecordingText
	case m.replayLoading:
		return prefix + "Loading telemetry"
	case m.loaded == nil:
		return prefix + "No telemetry"
	case m.worldLoading:
		return prefix + "Loading tiles"
	case m.world != nil:
		return prefix + map3dReadyText(m.camera)
	case m.worldErr != "":
		return prefix + "Pack unavailable"
	default:
		return prefix + "Idle"
	}
}
