//go:build windows

package desktop

import (
	"github.com/egoist/mygo"
	"github.com/egoist/mygo/ui"
)

type appSignals struct {
	status     *ui.Signal[uint64]
	catalog    *ui.Signal[uint64]
	review     *ui.Signal[uint64]
	map3d      *ui.Signal[uint64]
	map3dFrame *ui.Signal[uint64]
	playback   *ui.Signal[uint64]
	overlay    *ui.Signal[uint64]

	settingsOpen      *ui.Signal[bool]
	settingsTab       *ui.Signal[int]
	importMenu        *ui.Signal[bool]
	importOpen        *ui.Signal[bool]
	accountMenu       *ui.Signal[bool]
	accountDialog     *ui.Signal[bool]
	removeAccountOpen *ui.Signal[bool]
	map3dMode         *ui.Signal[int]
	map3dFloorOpen    *ui.Signal[bool]
	map3dFloorLabel   *ui.Signal[string]
	historyWidth      *ui.Signal[float32]
}

func newAppSignals() appSignals {
	return appSignals{
		status:            ui.NewSignal(uint64(1)),
		catalog:           ui.NewSignal(uint64(1)),
		review:            ui.NewSignal(uint64(1)),
		map3d:             ui.NewSignal(uint64(1)),
		map3dFrame:        ui.NewSignal(uint64(1)),
		playback:          ui.NewSignal(uint64(1)),
		overlay:           ui.NewSignal(uint64(1)),
		settingsOpen:      ui.NewSignal(false),
		settingsTab:       ui.NewSignal(0),
		importMenu:        ui.NewSignal(false),
		importOpen:        ui.NewSignal(false),
		accountMenu:       ui.NewSignal(false),
		accountDialog:     ui.NewSignal(false),
		removeAccountOpen: ui.NewSignal(false),
		map3dMode:         ui.NewSignal(map3dModeVideo),
		map3dFloorOpen:    ui.NewSignal(false),
		map3dFloorLabel:   ui.NewSignal(map3dFloorOptions[0]),
		historyWidth:      ui.NewSignal(float32(0)),
	}
}

func (a *app) ensureSignals() {
	if a.sig.status == nil {
		a.sig = newAppSignals()
	}
}

func bumpRev(sig *ui.Signal[uint64]) {
	if sig != nil {
		sig.Set(sig.Peek() + 1)
	}
}

func (a *app) syncBoundSignals() {
	if a.sig.status == nil {
		return
	}
	r := &a.review
	a.sig.settingsOpen.Set(r.settingsOpen)
	a.sig.settingsTab.Set(r.settingsTab)
	a.sig.importMenu.Set(r.importMenu)
	a.sig.importOpen.Set(r.importOpen)
	a.sig.accountMenu.Set(r.accountMenu)
	a.sig.accountDialog.Set(r.accountDialog)
	a.sig.removeAccountOpen.Set(r.removeAccountOpen)
	a.sig.map3dMode.Set(r.map3d.mode)
	a.sig.map3dFloorOpen.Set(r.map3d.floorSelectOpen)
	floor := r.map3d.camera.floorLabel
	if floor == "" {
		floor = map3dFloorOptions[0]
	}
	a.sig.map3dFloorLabel.Set(floor)
	a.sig.historyWidth.Set(r.historyWidth)
}

func (a *app) installSignalMirrors() {
	a.ensureSignals()
	r := &a.review
	ui.Watch(a.sig.settingsOpen.Get, func(open, _ bool) {
		r.settingsOpen = open
		bumpRev(a.sig.overlay)
	})
	ui.Watch(a.sig.settingsTab.Get, func(tab, _ int) {
		r.settingsTab = tab
	})
	ui.Watch(a.sig.importMenu.Get, func(open, _ bool) {
		r.importMenu = open
		if !open {
			r.importMenuBounds = ui.Rect{}
		}
		bumpRev(a.sig.overlay)
	})
	ui.Watch(a.sig.importOpen.Get, func(open, _ bool) {
		r.importOpen = open
		bumpRev(a.sig.overlay)
	})
	ui.Watch(a.sig.accountMenu.Get, func(open, _ bool) {
		r.accountMenu = open
		if !open {
			r.accountMenuBounds = ui.Rect{}
		}
		bumpRev(a.sig.overlay)
	})
	ui.Watch(a.sig.accountDialog.Get, func(open, _ bool) {
		r.accountDialog = open
		if !open {
			r.cancelAccountCheck()
		}
		bumpRev(a.sig.overlay)
	})
	ui.Watch(a.sig.removeAccountOpen.Get, func(open, _ bool) {
		r.removeAccountOpen = open
		bumpRev(a.sig.overlay)
	})
	ui.Watch(a.sig.map3dFloorOpen.Get, func(open, _ bool) {
		r.map3d.floorSelectOpen = open
		bumpRev(a.sig.overlay)
	})
	ui.Watch(a.sig.historyWidth.Get, func(w, _ float32) {
		r.historyWidth = w
		bumpRev(a.sig.overlay)
	})
}

func (a *app) postUI(fn func()) {
	if a.window != nil {
		a.window.Update(func() {
			if !a.closed {
				fn()
			}
		})
		return
	}
	mygo.RunOnMain(func() {
		if !a.closed {
			fn()
		}
	})
}

func (a *app) notifyStatus() {
	bumpRev(a.sig.status)
}

func (a *app) notifyCatalog() {
	a.syncBoundSignals()
	bumpRev(a.sig.catalog)
}

func (a *app) notifyReview() {
	a.syncBoundSignals()
	bumpRev(a.sig.review)
	bumpRev(a.sig.overlay)
}

func (a *app) notifyMap3D() {
	a.syncBoundSignals()
	bumpRev(a.sig.map3d)
	bumpRev(a.sig.overlay)
}

func (a *app) notifyMap3DFrame() {
	bumpRev(a.sig.map3dFrame)
}

func (a *app) notifyPlayback() {
	bumpRev(a.sig.playback)
}

func (a *app) notifyOverlay() {
	bumpRev(a.sig.overlay)
}
