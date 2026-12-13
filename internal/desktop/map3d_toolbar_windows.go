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
		a.map3dAlignedPlaybackButton(c, m)
		a.map3dCameraToggles(c, m)
		a.map3dOverlayToggles(c, m)
		a.map3dFloorControl(c, m)
		a.map3dResetControl(c, m)
		a.map3dLOSControls(c, m)
		ui.Spacer(c).Grow(1)
		sunbeam.Badge(c, a.map3dStatusBadgeText())
	})
}

func (a *app) map3dAlignedPlaybackButton(c *ui.Context, m *map3dState) {
	if m.mode != map3dModeMap {
		return
	}
	p := a.review.preview.player
	if p == nil || !p.Ready() || p.Err() != nil {
		return
	}
	_, aligned := a.currentMap3DClockState(c.Now())
	if !aligned {
		return
	}
	label := map3dPlayLabel
	if p.Playing() {
		label = map3dPauseLabel
	}
	if sunbeam.Button(c, label).Clicked() {
		if p.Playing() {
			p.Pause()
		} else {
			a.player.stop()
			p.Play()
		}
		a.window.Invalidate()
	}
}

func (a *app) map3dCameraToggles(c *ui.Context, m *map3dState) {
	follow := m.camera.follow
	if sunbeam.Checkbox(c, &follow, map3dFollowLabel).Changed() {
		m.camera.follow = follow
		m.camera.bump()
		a.window.Invalidate()
	}
	hideRoofs := m.camera.hideRoofs
	if sunbeam.Checkbox(c, &hideRoofs, map3dHideRoofsLabel).Changed() {
		m.camera.hideRoofs = hideRoofs
		m.camera.bump()
		a.window.Invalidate()
	}
	creases := m.camera.creases
	if sunbeam.Checkbox(c, &creases, map3dCreasesLabel).Changed() {
		m.camera.creases = creases
		m.camera.bump()
		a.window.Invalidate()
	}
	ssao := m.camera.ssao
	if sunbeam.Checkbox(c, &ssao, map3dSSAOlabel).Changed() {
		m.camera.ssao = ssao
		m.camera.bump()
		a.window.Invalidate()
	}
}

func (a *app) map3dFloorControl(c *ui.Context, m *map3dState) {
	prev := m.camera.floorLabel
	if m.camera.floorLabel == "" {
		m.camera.floorLabel = map3dFloorOptions[0]
	}
	sunbeam.Select(c, &m.floorSelect, &m.camera.floorLabel, map3dFloorOptions).
		Width(map3dFloorSelectWidth).Label(map3dFloorLabel)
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

func (a *app) map3dIndependentClockBar(c *ui.Context, duration time.Duration) {
	m := &a.review.map3d
	label := map3dPlayLabel
	if m.clock.playing {
		label = map3dPauseLabel
	}
	ui.Row(c).FillWidth().AlignItems(ui.Center).Gap(reviewGap).Children(func() {
		if sunbeam.Button(c, label).Disabled(duration <= 0).Clicked() {
			m.clock.toggle(c.Now())
			a.window.Invalidate()
		}
		pos := clampMatchTime(m.clock.position, duration)
		value := float64(pos)
		sunbeam.Slider(c, &value, 0, max(1, float64(duration))).Grow(1).
			Label(map3dMatchClockBadge).Disabled(duration <= 0)
		if duration > 0 && time.Duration(value) != pos {
			m.clock.seek(time.Duration(value), duration)
			a.window.Invalidate()
		}
		reviewTimelineReadout(c, pos, max(0, duration))
		sunbeam.Badge(c, map3dMatchClockBadge)
	})
}
