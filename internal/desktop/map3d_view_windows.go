//go:build windows

package desktop

import (
	"runtime"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/egoist/mygo/native"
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
		if mode != map3dModeVideo {
			a.ensureMap3DReplay()
			a.ensureMap3DWorld()
		}
		a.notifyMap3D()
	})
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
	dirty := true
	loop := ui.OnFrame(func(f ui.Frame) bool {
		if a.closed {
			return false
		}
		dirty = false
		keepRunning := a.syncMap3DViewport(viewportBox.Bounds(), c.Scale().Peek(), f.Now)
		return dirty || keepRunning
	})
	ui.Effect(func() {
		_, _ = size.Get(), c.Scale().Get()
		_, _, _ = a.sig.map3dFrame.Get(), a.sig.map3d.Get(), a.sig.review.Get()
		_, _ = a.sig.playback.Get(), heightVal.Get()
		dirty = true
		loop.Start()
	})
}

func (a *app) map3dViewportBox(heightVal *ui.Memo[float32]) ui.Element {
	c := ui.Current()
	return ui.Box().Style(
		s.Height(func() s.Length { return s.Px(heightVal.Get()) }), s.NoShrink(true),
		s.Align(s.Center), s.Justify(s.Center), s.Background(sunbeam.Substrate), s.Overflow(s.Clip),
	).Children(func() {
		ui.Image(a.ensureMap3DTexture()).Fit(ui.FillBox).
			Style(s.Position(s.Absolute), s.Top(0), s.Right(0), s.Bottom(0), s.Left(0)).
			OnPointer(func(ev ui.PointerEvent) { a.handleMap3DPointer(ev, c.Scale().Peek()) }).
			OnScroll(a.handleMap3DScroll)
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
	case m.viewFailed:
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
	m.invalidatePackProbe()
	a.ensureMap3DReplay()
	a.ensureMap3DWorld()
	a.notifyMap3D()
}

func (a *app) syncMap3DViewport(bounds ui.Rect, scale float32, now time.Time) bool {
	m := &a.review.map3d
	w, h := map3dPixelSize(bounds, scale)
	canShow := a.canShowMap3DViewport()
	if w > 0 && h > 0 && m.shouldPrewarmView(a.review.selected.ID, canShow) {
		_ = a.ensureMap3DView(w, h)
	}
	if !canShow || w == 0 || h == 0 {
		return a.tickHiddenMap3DViewport(canShow, now)
	}
	if m.view == nil {
		return false
	}
	renderW, renderH, waitResize := m.applyPendingResize(w, h, now)
	return a.presentMap3DFrame(renderW, renderH, now) || waitResize
}

func (a *app) tickHiddenMap3DViewport(canShow bool, now time.Time) bool {
	m := &a.review.map3d
	keep := false
	if !m.boundsPrimed && canShow {
		m.boundsPrimed, keep = true, true
	}
	return a.tickUnalignedMap3DClock(now) || keep
}

func (a *app) canShowMap3DViewport() bool {
	msg, _, _ := a.map3dViewportCardState()
	return a.review.map3d.mode != map3dModeVideo && msg == ""
}

func (a *app) ensureMap3DView(w, h uint32) bool {
	m := &a.review.map3d
	if m.view != nil || m.viewFailed {
		return m.view != nil
	}
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	view, err := map3d.CreateView(map3d.ViewDesc{WidthPx: w, HeightPx: h})
	if err != nil {
		m.viewFailed = true
		return false
	}
	m.texture = a.ensureMap3DTexture()
	m.view, m.pixelW, m.pixelH = view, w, h
	m.resizePending, m.hasSentCam, m.hasSentOverlay = false, false, false
	m.zoneCache = map3dZoneCache{}
	m.worldBound, m.tracksAppended, m.hasSeek = false, false, false
	return true
}

func (a *app) presentMap3DFrame(w, h uint32, now time.Time) bool {
	m := &a.review.map3d
	a.bindWorldAndTracks(m)
	step := a.resolveActiveMap3DPlayback(now)
	if step.notify {
		a.notifyPlayback()
	}
	updateMap3DFollow(m, step.gameTime)
	a.maybeUpdateMap3DNeighborhood()
	a.maybeUpdateMap3DLOS(step.gameTime)
	a.maybeUpdateMap3DAutoFloor(step.gameTime)
	m.syncOverlay(step.gameTime)
	m.syncCamera(w, h, now)
	frameStatus, status, err := m.view.PresentIfDirty()
	if err == nil && status == map3d.OK {
		a.presentSharedMap3DFrame(m)
	}
	return needsMap3DFrameTick(step.playing, status, frameStatus.Flags) || m.needsSSAOSettleTick(now)
}

func (a *app) presentSharedMap3DFrame(m *map3dState) {
	info, err := m.view.SharedInfo()
	if err != nil || info.Handle == 0 || info.Width == 0 || info.Height == 0 {
		return
	}
	tex := m.lookupOrShareTexture(info, native.ShareTexture)
	if tex == nil {
		return
	}
	a.ensureMap3DTexture().PresentDXGI(tex, int(info.Width), int(info.Height), nil)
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

type map3dPlaybackStep struct {
	gameTime time.Duration
	playing  bool
	notify   bool
}

func (a *app) resolveActiveMap3DPlayback(now time.Time) map3dPlaybackStep {
	duration := a.activeMap3DDuration()
	if gt, playing, ok := a.alignedVideoClock(duration); ok {
		return map3dPlaybackStep{gameTime: gt, playing: playing}
	}
	wasPlaying := a.review.map3d.clock.playing
	gt := a.review.map3d.clock.advance(now, duration)
	return map3dPlaybackStep{gameTime: gt, playing: a.review.map3d.clock.playing, notify: wasPlaying}
}

func (a *app) tickUnalignedMap3DClock(now time.Time) bool {
	m := &a.review.map3d
	if m.mode == map3dModeVideo || m.loaded == nil || !m.clock.playing {
		return false
	}
	if _, aligned := a.currentMap3DClockState(now); !aligned {
		m.clock.advance(now, a.activeMap3DDuration())
		a.notifyPlayback()
		return m.clock.playing
	}
	return false
}
