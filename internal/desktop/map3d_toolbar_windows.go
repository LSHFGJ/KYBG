//go:build windows

package desktop

import (
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

const map3dFloorSelectWidth = 22 * sunbeam.SpaceUnit

func (a *app) map3dToolbar() {
	m := &a.review.map3d
	ui.Row().Style(s.Width(s.Fill), s.Wrap(true), s.Align(s.Center), s.Gap(reviewGap)).Children(func() {
		a.map3dCameraToggles(m)
		a.map3dOverlayToggles(m)
		a.map3dFloorControl(m)
		a.map3dResetControl(m)
		a.map3dLOSControls(m)
	})
}

func (a *app) map3dCameraToggle(field *bool, label string) {
	sig := ui.NewSignal(*field)
	ui.Watch(func() bool {
		_ = a.sig.map3d.Get()
		return *field
	}, func(v, _ bool) {
		sig.Set(v)
	})
	sunbeam.Checkbox(sig, label).OnChange(func() {
		*field = sig.Peek()
		a.review.map3d.camera.bump()
		a.notifyMap3D()
	})
}

func (a *app) map3dCameraToggles(m *map3dState) {
	a.map3dCameraToggle(&m.camera.follow, map3dFollowLabel)
	a.map3dCameraToggle(&m.camera.hideRoofs, map3dHideRoofsLabel)
	a.map3dCameraToggle(&m.camera.creases, map3dCreasesLabel)
	a.map3dCameraToggle(&m.camera.ssao, map3dSSAOlabel)
	a.map3dCameraToggle(&m.camera.basemap, map3dBasemapLabel)
}

func (a *app) map3dFloorControl(m *map3dState) {
	if m.camera.floorLabel == "" {
		m.camera.floorLabel = map3dFloorOptions[0]
	}
	sunbeam.Select(a.sig.map3dFloorLabel, map3dFloorOptions, a.sig.map3dFloorOpen).
		Style(s.MinWidth(0), s.Width(map3dFloorSelectWidth)).
		Label(map3dFloorLabel)
	ui.Watch(a.sig.map3dFloorLabel.Get, func(label, _ string) {
		if label == "" || label == m.camera.floorLabel {
			return
		}
		m.camera.floorLabel = label
		m.floorProbe.hasResult = false
		m.floorProbe.at = time.Time{}
		m.camera.bump()
		a.notifyMap3D()
	})
}

func (a *app) map3dResetControl(m *map3dState) {
	sunbeam.Button(map3dResetCameraLabel).OnClick(func() {
		m.camera.reset(initialReplayTarget(m.loaded, m.atlas))
		a.notifyMap3D()
	})
}

func (a *app) map3dLOSControls(m *map3dState) {
	sig := ui.NewSignal(m.losEnabled)
	ui.Watch(func() bool {
		_ = a.sig.map3d.Get()
		return m.losEnabled
	}, func(v, _ bool) {
		sig.Set(v)
	})
	sunbeam.Checkbox(sig, map3dLOSLabel).OnChange(func() {
		los := sig.Peek()
		m.losEnabled = los
		m.losGen = 0
		if !los {
			m.losText = ""
			m.losRay = map3dLOSRay{}
		}
		m.camera.bump()
		a.notifyMap3D()
	})
	ui.Show(func() bool {
		_ = a.sig.map3d.Get()
		return m.losEnabled && m.losText != ""
	}, func() {
		sunbeam.Badge(func() string {
			_ = a.sig.map3d.Get()
			return m.losText
		})
	})
}
