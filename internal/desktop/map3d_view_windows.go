//go:build windows

package desktop

import (
	"runtime"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/map3d"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

const map3dToolbarReserveHeight = 14 * sunbeam.SpaceUnit

func (a *app) reviewModeSwitcher() {
	m := &a.review.map3d
	sunbeam.Segmented(a.sig.map3dMode, map3dModeVideoLabel, map3dModeMapLabel, map3dModeSplitLabel).
		Style(s.MarginRight(reviewGap)).Label("Viewport mode")
	ui.Watch(a.sig.map3dMode.Get, func(mode, _ int) {
		if mode == m.prevMode {
			return
		}
		m.mode, m.prevMode, m.boundsPrimed = mode, mode, false
		if mode == map3dModeVideo {
			m.overlaySnapshot = nil
			m.host.hide()
		} else {
			a.ensureMap3DReplay()
			a.ensureMap3DWorld()
		}
		a.notifyMap3D()
	})
}

func (a *app) hasMap3DOverlayOpen(viewportBounds ui.Rect) bool {
	r := &a.review
	return r.settingsOpen || r.importOpen || r.accountDialog || r.removeAccountOpen || r.map3d.floorSelectOpen || floatingPopoverOverlaps(r, viewportBounds)
}

func (a *app) renderMap3DReviewArea(heightVal *ui.Memo[float32]) {
	a.ensureMap3DReplay()
	a.ensureMap3DWorld()
	var viewportBox ui.Element
	if a.sig.map3dMode.Get() == map3dModeSplit {
		hStyle := s.Height(func() s.Length { return s.Px(heightVal.Get()) })
		ui.Row().Style(s.Width(s.Fill), hStyle, s.NoShrink(true)).Children(func() {
			a.reviewVideoSurfaceBox(heightVal).Style(s.Grow(1), s.MinWidth(0))
			ui.Box().Style(s.Width(sunbeam.SpaceHairline), s.Height(s.Fill), s.NoShrink(true),
				s.Background(func() s.Color { return sunbeam.Colors().Border }))
			viewportBox = a.map3dViewportBox(heightVal).Style(s.Grow(1), s.MinWidth(0))
		})
	} else {
		a.review.previewMenuOpen, a.review.previewMenuBounds = false, ui.Rect{}
		viewportBox = a.map3dViewportBox(heightVal).Style(s.Width(s.Fill))
	}
	a.installMap3DSyncEffect(viewportBox, heightVal)
}

func (a *app) installMap3DSyncEffect(viewportBox ui.Element, heightVal *ui.Memo[float32]) {
	c, size := ui.Current(), viewportBox.Size()
	var cancelTick func()
	ui.OnCleanup(func() {
		if cancelTick != nil {
			cancelTick()
			cancelTick = nil
		}
	})
	scheduleTick := func() {
		if cancelTick == nil {
			cancelTick = c.After(reviewFrameRefreshInterval, func() {
				cancelTick = nil
				if !a.closed {
					a.notifyPlayback()
				}
			})
		}
	}
	ui.Effect(func() {
		_, _, _, _, _, _ = size.Get(), a.sig.map3d.Get(), a.sig.review.Get(), a.sig.playback.Get(), a.sig.overlay.Get(), heightVal.Get()
		if a.syncMap3DViewport(viewportBox.Bounds(), scheduleTick) {
			viewportBox.Repaint()
		}
	})
}

func (a *app) map3dViewportBox(heightVal *ui.Memo[float32]) ui.Element {
	box := ui.Box().Style(
		s.Height(func() s.Length { return s.Px(heightVal.Get()) }), s.NoShrink(true),
		s.Align(s.Center), s.Justify(s.Center), s.Background(sunbeam.Substrate),
	).Draw(func(p *ui.Painter, bounds ui.Rect) {
		if snap := a.review.map3d.overlaySnapshot; snap != nil {
			p.Image(snap, bounds, ui.FillBox)
		}
	})
	return box.Children(func() {
		ui.Dynamic(func() {
			_, _ = a.sig.map3d.Get(), a.sig.review.Get()
			if msg, showLoad, showRetry := a.map3dViewportCardState(); msg != "" {
				a.renderMap3DViewportCard(msg, showLoad, showRetry)
			}
		})
	})
}

func (a *app) renderMap3DViewportCard(msg string, showLoad, showRetry bool) {
	sunbeam.Card(func() {
		ui.Column().Style(s.Align(s.Center), s.Gap(reviewGap), s.Padding(reviewInset)).Children(func() {
			reviewMuted(msg)
			if !showLoad && !showRetry {
				return
			}
			ui.Row().Style(s.Gap(reviewGap), s.Align(s.Center)).Children(func() {
				if showLoad {
					sunbeam.Button(map3dLoadJSONButtonLabel).Disabled(a.review.map3d.browsingJSON).OnClick(a.browseMap3DTelemetryJSON)
				}
				if showRetry {
					sunbeam.Button(map3dRetryButtonLabel).OnClick(a.retryMap3DLoad)
				}
			})
		})
	})
}

func (a *app) map3dViewportCardState() (string, bool, bool) {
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
	}
	return "", false, false
}

func (a *app) retryMap3DLoad() {
	m := &a.review.map3d
	if m.replayErr != "" {
		m.replayErr, m.replayLoadID = "", ""
	}
	if m.worldErr != "" {
		m.worldErr, m.worldSlug, m.worldDir = "", "", ""
	}
	a.ensureMap3DReplay()
	a.ensureMap3DWorld()
	a.notifyMap3D()
}

func (a *app) syncMap3DViewport(bounds ui.Rect, scheduleTick func()) bool {
	m, rect := &a.review.map3d, map3dPixelBounds(a.window.NativeHandle(), bounds)
	if !a.canShowMap3DViewport(bounds) || rect.w <= 0 || rect.h <= 0 {
		changed := a.hideMap3DViewportForOverlay(bounds, rect)
		if !m.boundsPrimed && a.canShowMap3DViewport(bounds) {
			m.boundsPrimed = true
			scheduleTick()
		}
		a.tickUnalignedMap3DClock(scheduleTick)
		return changed
	}
	m.host.camera, m.host.onInput = &m.camera, a.notifyMap3D
	had := m.overlaySnapshot != nil
	if !m.host.ensure(a.window.NativeHandle(), rect) || !a.ensureMap3DView(rect) {
		m.overlaySnapshot = nil
		m.host.hide()
		return had
	}
	if m.host.setBounds(rect) {
		_ = m.view.Resize(uint32(rect.w), uint32(rect.h))
	}
	m.overlaySnapshot = nil
	m.host.show()
	a.presentMap3DFrame(rect, scheduleTick)
	return had
}

func (a *app) hideMap3DViewportForOverlay(bounds ui.Rect, rect map3dPixelRect) bool {
	m, prev := &a.review.map3d, a.review.map3d.overlaySnapshot
	if m.mode != map3dModeVideo && a.hasMap3DOverlayOpen(bounds) && rect.w > 0 && rect.h > 0 {
		if m.host.visible && m.overlaySnapshot == nil {
			m.overlaySnapshot = captureParentClientRect(a.window.NativeHandle(), m.host.bounds)
		}
	} else {
		m.overlaySnapshot = nil
	}
	m.host.hide()
	return m.overlaySnapshot != prev
}

func (a *app) canShowMap3DViewport(viewportBounds ui.Rect) bool {
	msg, _, _ := a.map3dViewportCardState()
	return a.review.map3d.mode != map3dModeVideo && !a.hasMap3DOverlayOpen(viewportBounds) && msg == ""
}

func (a *app) ensureMap3DView(rect map3dPixelRect) bool {
	m := &a.review.map3d
	if m.view != nil || m.viewFailed || m.host.hwnd == 0 {
		return m.view != nil
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	view, err := map3d.CreateView(map3d.ViewDesc{ChildHWND: m.host.hwnd, WidthPx: uint32(rect.w), HeightPx: uint32(rect.h)})
	if err != nil {
		m.viewFailed = true
		return false
	}
	m.view, m.worldBound, m.tracksAppended, m.hasSeek = view, false, false, false
	return true
}

func (a *app) presentMap3DFrame(rect map3dPixelRect, scheduleTick func()) {
	m := &a.review.map3d
	a.bindWorldAndTracks(m)
	gameTime, playing := a.resolveActiveMap3DPlayback(ui.Current().Now())
	if m.camera.follow && m.loaded != nil && m.loaded.sampler != nil && m.loaded.playerID != "" {
		if sample, ok := m.loaded.sampler.Sample(m.loaded.playerID, gameTime); ok {
			m.camera.setTarget(float3Target(sample.World))
		}
	}
	a.maybeUpdateMap3DNeighborhood()
	a.maybeUpdateMap3DLOS(gameTime)
	a.maybeUpdateMap3DAutoFloor(gameTime)
	_ = m.view.SetOverlay(buildMap3DOverlay(m, gameTime))
	if us := gameTime.Microseconds(); !m.hasSeek || m.lastSeekUs != us {
		if m.view.SeekMatchUs(us) == nil {
			m.hasSeek, m.lastSeekUs = true, us
		}
	}
	_ = m.view.SetCamera(m.camera.buildCamera(uint32(rect.w), uint32(rect.h)))
	if _, status, _ := m.view.PresentIfDirty(); needsMap3DFrameTick(playing, status) {
		scheduleTick()
	}
}

func (a *app) bindWorldAndTracks(m *map3dState) {
	if !m.worldBound && m.world != nil && m.view.BindWorld(m.world) == nil {
		m.worldBound = true
	}
	if !m.tracksAppended && m.loaded != nil && (len(m.loaded.trackPoints) == 0 || m.view.Append(m.loaded.trackPoints) == nil) {
		m.tracksAppended = true
	}
}

func (a *app) activeMap3DDuration() time.Duration {
	if m := &a.review.map3d; m.loaded != nil && m.loaded.duration > 0 {
		return m.loaded.duration
	}
	return a.review.data.Duration
}

func (a *app) alignedVideoClock(duration time.Duration) (time.Duration, bool, bool) {
	if p := a.review.preview.player; p != nil && p.Ready() && p.Err() == nil {
		if gt, aligned := deriveMatchTime(a.review.data.Events, p.Position(), duration); aligned {
			return gt, p.Playing(), true
		}
	}
	return 0, false, false
}

func (a *app) currentMap3DClockState(time.Time) (time.Duration, bool) {
	duration := a.activeMap3DDuration()
	if gt, _, ok := a.alignedVideoClock(duration); ok {
		return gt, true
	}
	return clampMatchTime(a.review.map3d.clock.position, duration), false
}

func (a *app) resolveActiveMap3DPlayback(now time.Time) (time.Duration, bool) {
	duration := a.activeMap3DDuration()
	if gt, playing, ok := a.alignedVideoClock(duration); ok {
		return gt, playing
	}
	return a.review.map3d.clock.advance(now, duration), a.review.map3d.clock.playing
}

func (a *app) tickUnalignedMap3DClock(scheduleTick func()) {
	m := &a.review.map3d
	if m.mode == map3dModeVideo || m.loaded == nil || !m.clock.playing {
		return
	}
	now := ui.Current().Now()
	if _, aligned := a.currentMap3DClockState(now); !aligned && (m.clock.advance(now, a.activeMap3DDuration()) >= 0) && m.clock.playing {
		scheduleTick()
	}
}
