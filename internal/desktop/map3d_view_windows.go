//go:build windows

package desktop

import (
	"runtime"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/egoist/mygo/ui"
)

const map3dToolbarReserveHeight = 14 * sunbeam.SpaceUnit

func (a *app) reviewModeSwitcher(c *ui.Context) {
	m := &a.review.map3d
	sunbeam.Segmented(c, &m.mode, map3dModeVideoLabel, map3dModeMapLabel, map3dModeSplitLabel).
		MarginRight(reviewGap).Label("Viewport mode")
	if m.mode == m.prevMode {
		return
	}
	m.prevMode = m.mode
	m.boundsPrimed = false
	if m.mode == map3dModeVideo {
		m.host.hide()
	} else {
		a.ensureMap3DReplay()
		a.ensureMap3DWorld()
	}
	a.window.Invalidate()
}

func (a *app) hasMap3DOverlayOpen(viewportBounds ui.Rect) bool {
	r := &a.review
	return r.settingsOpen || r.importOpen || r.importMenu || r.alignmentOpen ||
		r.accountDialog || r.accountMenu || r.removeAccountOpen || r.map3d.floorSelect.Open ||
		a.floatingPopoverOverlaps(viewportBounds)
}

func (a *app) floatingPopoverOverlaps(viewportBounds ui.Rect) bool {
	r := &a.review
	return (r.recorderStatusOpen && map3dRectsOverlap(r.recorderStatusBounds, viewportBounds)) ||
		(r.titleNoticeOpen && map3dRectsOverlap(r.titleNoticeBounds, viewportBounds))
}

func map3dRectsOverlap(a, b ui.Rect) bool {
	if a.W <= 0 || a.H <= 0 || b.W <= 0 || b.H <= 0 {
		return false
	}
	return a.X < b.X+b.W && a.X+a.W > b.X && a.Y < b.Y+b.H && a.Y+a.H > b.Y
}

func (a *app) renderMap3DReviewArea(c *ui.Context, height float32) {
	m := &a.review.map3d
	a.ensureMap3DReplay()
	a.ensureMap3DWorld()

	_, aligned := a.currentMap3DClockState(c.Now())
	viewportHeight := max(reviewVideoMinHeight-map3dToolbarReserveHeight, height-map3dToolbarReserveHeight)
	var viewportBox ui.Element

	ui.Column(c).FillWidth().Gap(sunbeam.SpaceUnit).Children(func() {
		a.map3dToolbar(c)
		if m.mode == map3dModeSplit {
			ui.Row(c).FillWidth().Height(viewportHeight).Shrink(0).Gap(reviewGap).Children(func() {
				a.reviewVideoSurfaceBox(c, viewportHeight).Grow(1).MinWidth(0)
				viewportBox = a.map3dViewportBox(c, viewportHeight).Grow(1).MinWidth(0)
			})
		} else {
			viewportBox = a.map3dViewportBox(c, viewportHeight).FillWidth()
		}
		if !aligned && m.loaded != nil {
			a.map3dIndependentClockBar(c, a.activeMap3DDuration())
		}
	})
	a.syncMap3DViewport(c, viewportBox.Bounds())
}

func (a *app) map3dViewportBox(c *ui.Context, height float32) ui.Element {
	msg, showLoad, showRetry := a.map3dViewportCardState()
	box := ui.Box(c).Height(height).Shrink(0).Center().Background(sunbeam.Substrate)
	if msg == "" {
		return box
	}
	return box.Children(func() {
		sunbeam.Card(c, func() {
			ui.Column(c).AlignItems(ui.Center).Gap(reviewGap).Padding(reviewInset).Children(func() {
				reviewMuted(c, msg)
				if showLoad || showRetry {
					ui.Row(c).Gap(reviewGap).AlignItems(ui.Center).Children(func() {
						if showLoad {
							if sunbeam.Button(c, map3dLoadJSONButtonLabel).Disabled(a.review.map3d.browsingJSON).Clicked() {
								a.browseMap3DTelemetryJSON()
							}
						}
						if showRetry {
							if sunbeam.Button(c, map3dRetryButtonLabel).Clicked() {
								a.retryMap3DLoad()
							}
						}
					})
				}
			})
		})
	})
}

func (a *app) map3dViewportCardState() (message string, showLoadButton, showRetry bool) {
	m := &a.review.map3d
	switch {
	case a.review.selected.ID == "":
		return map3dChooseRecordingText, false, false
	case m.replayLoading:
		return map3dLoadingTelemetryText, false, false
	case m.replayErr != "":
		return map3dTelemetryErrorPrefix + m.replayErr, true, true
	case m.loaded == nil:
		return map3dNoTelemetryText, true, false
	case m.worldLoading:
		return map3dLoadingWorldText, false, false
	case m.worldErr != "":
		return m.worldErr, false, true
	case m.world == nil:
		return map3dAtlasMissingText, false, false
	case m.host.failed || m.viewFailed:
		return map3dViewportErrorText, false, false
	default:
		return "", false, false
	}
}

func (a *app) retryMap3DLoad() {
	m := &a.review.map3d
	if m.replayErr != "" {
		m.replayErr = ""
		m.replayLoadID = ""
	}
	if m.worldErr != "" {
		m.worldErr = ""
		m.worldSlug = ""
		m.worldDir = ""
	}
	a.ensureMap3DReplay()
	a.ensureMap3DWorld()
	a.window.Invalidate()
}

func (a *app) syncMap3DViewport(c *ui.Context, bounds ui.Rect) {
	m := &a.review.map3d
	rect := map3dPixelBounds(a.window.NativeHandle(), bounds)
	if !a.canShowMap3DViewport(bounds) || rect.w <= 0 || rect.h <= 0 {
		m.host.hide()
		a.primeMap3DBounds(c, bounds)
		a.tickUnalignedMap3DClock(c)
		return
	}
	m.host.camera = &m.camera
	m.host.onInput = a.window.Invalidate
	if !m.host.ensure(a.window.NativeHandle(), rect) || !a.ensureMap3DView(rect) {
		m.host.hide()
		return
	}
	if m.host.setBounds(rect) {
		_ = m.view.Resize(uint32(rect.w), uint32(rect.h))
	}
	m.host.show()
	a.presentMap3DFrame(c, rect)
}

func (a *app) canShowMap3DViewport(viewportBounds ui.Rect) bool {
	if a.review.map3d.mode == map3dModeVideo || a.hasMap3DOverlayOpen(viewportBounds) {
		return false
	}
	cardMsg, _, _ := a.map3dViewportCardState()
	return cardMsg == ""
}

func (a *app) primeMap3DBounds(c *ui.Context, viewportBounds ui.Rect) {
	m := &a.review.map3d
	if !m.boundsPrimed && a.canShowMap3DViewport(viewportBounds) {
		m.boundsPrimed = true
		c.Invalidate()
	}
}

func (a *app) ensureMap3DView(rect map3dPixelRect) bool {
	m := &a.review.map3d
	if m.view != nil {
		return true
	}
	if m.viewFailed || m.host.hwnd == 0 {
		return false
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	view, err := map3d.CreateView(map3d.ViewDesc{
		ChildHWND: m.host.hwnd,
		WidthPx:   uint32(rect.w),
		HeightPx:  uint32(rect.h),
	})
	if err != nil {
		m.viewFailed = true
		return false
	}
	m.view = view
	m.worldBound = false
	m.tracksAppended = false
	m.hasSeek = false
	return true
}

func (a *app) presentMap3DFrame(c *ui.Context, rect map3dPixelRect) {
	m := &a.review.map3d
	a.bindWorldAndTracks(m)
	gameTime, playing := a.resolveActiveMap3DPlayback(c.Now())
	if m.camera.follow && m.loaded != nil && m.loaded.sampler != nil && m.loaded.playerID != "" {
		if sample, ok := m.loaded.sampler.Sample(m.loaded.playerID, gameTime); ok {
			m.camera.setTarget(float3Target(sample.World))
		}
	}
	a.maybeUpdateMap3DNeighborhood()
	a.maybeUpdateMap3DLOS(gameTime)
	a.maybeUpdateMap3DAutoFloor(gameTime)
	_ = m.view.SetOverlay(buildMap3DOverlay(m, gameTime))
	if !m.hasSeek || m.lastSeekUs != gameTime.Microseconds() {
		if err := m.view.SeekMatchUs(gameTime.Microseconds()); err == nil {
			m.hasSeek = true
			m.lastSeekUs = gameTime.Microseconds()
		}
	}
	_ = m.view.SetCamera(m.camera.buildCamera(uint32(rect.w), uint32(rect.h)))
	_, status, _ := m.view.PresentIfDirty()
	if needsMap3DFrameTick(playing, status) {
		c.After(reviewFrameRefreshInterval)
	}
}

func (a *app) bindWorldAndTracks(m *map3dState) {
	if !m.worldBound && m.world != nil {
		if err := m.view.BindWorld(m.world); err == nil {
			m.worldBound = true
		}
	}
	if !m.tracksAppended && m.loaded != nil {
		if len(m.loaded.trackPoints) == 0 {
			m.tracksAppended = true
		} else if err := m.view.Append(m.loaded.trackPoints); err == nil {
			m.tracksAppended = true
		}
	}
}

func (a *app) activeMap3DDuration() time.Duration {
	m := &a.review.map3d
	if m.loaded != nil && m.loaded.duration > 0 {
		return m.loaded.duration
	}
	return a.review.data.Duration
}

func (a *app) currentMap3DClockState(now time.Time) (time.Duration, bool) {
	r := &a.review
	p := r.preview.player
	videoReady := p != nil && p.Ready() && p.Err() == nil
	duration := a.activeMap3DDuration()
	if videoReady {
		if gt, aligned := deriveMatchTime(r.data.Events, p.Position(), duration); aligned {
			return gt, true
		}
	}
	return clampMatchTime(r.map3d.clock.position, duration), false
}

func (a *app) resolveActiveMap3DPlayback(now time.Time) (time.Duration, bool) {
	r := &a.review
	p := r.preview.player
	videoReady := p != nil && p.Ready() && p.Err() == nil
	duration := a.activeMap3DDuration()
	if videoReady {
		if gt, aligned := deriveMatchTime(r.data.Events, p.Position(), duration); aligned {
			return gt, p.Playing()
		}
	}
	return r.map3d.clock.advance(now, duration), r.map3d.clock.playing
}

func (a *app) tickUnalignedMap3DClock(c *ui.Context) {
	m := &a.review.map3d
	if m.mode == map3dModeVideo || m.loaded == nil || !m.clock.playing {
		return
	}
	_, aligned := a.currentMap3DClockState(c.Now())
	if !aligned {
		m.clock.advance(c.Now(), a.activeMap3DDuration())
		if m.clock.playing {
			c.After(reviewFrameRefreshInterval)
		}
	}
}
