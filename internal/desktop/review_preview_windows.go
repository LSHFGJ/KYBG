//go:build windows

package desktop

import (
	"context"
	"io"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
	"github.com/egoist/mygo/ui/video"
)

// MyGo can receive paused Media Foundation frames after its last wake.
const (
	reviewFrameRefreshInterval = 16 * time.Millisecond
	reviewFrameRefreshWindow   = 700 * time.Millisecond
)

type reviewPreview struct {
	player       *ui.VideoPlayer
	lease        io.Closer
	cancel       context.CancelFunc
	failed       bool
	refreshUntil time.Time
}

func (p *reviewPreview) close() {
	if p.cancel != nil {
		p.cancel()
	}
	if p.player != nil {
		p.player.Close()
	}
	if p.lease != nil {
		_ = p.lease.Close()
	}
	*p = reviewPreview{}
}

func (p *reviewPreview) seek(position time.Duration) {
	p.player.Seek(position)
	if !p.player.Playing() {
		p.refreshUntil = time.Now().Add(reviewFrameRefreshWindow)
	}
}

func (a *app) loadReviewPreview() {
	r := &a.review
	r.preview.close()
	ctx, cancel := context.WithCancel(r.ctx)
	r.preview.cancel = cancel
	root, id := r.root, r.selected.ID
	go func() {
		recording, lease, err := lockReviewPreview(root, id)
		if err != nil {
			a.postUI(func() {
				if ctx.Err() == nil {
					a.review.preview.failed = true
					a.notifyReview()
				}
			})
			return
		}
		release := context.AfterFunc(ctx, func() { _ = lease.Close() })
		a.postUI(func() {
			if !release() {
				return
			}
			if ctx.Err() != nil {
				_ = lease.Close()
				return
			}
			a.startReviewPreview(recording.Path, lease)
		})
	}()
}

func lockReviewPreview(root, id string) (recordinglibrary.Recording, io.Closer, error) {
	library, err := recordinglibrary.Open(recordinglibrary.Options{Root: root})
	if err != nil {
		return recordinglibrary.Recording{}, nil, err
	}
	defer func() { _ = library.Close() }()
	return library.LockRecording(id)
}

func (a *app) startReviewPreview(path string, lease io.Closer) {
	p := &a.review.preview
	player, err := video.Open(path)
	if err != nil {
		p.failed = true
		_ = lease.Close()
	} else {
		player.Pause()
		p.player, p.lease = player, lease
		p.refreshUntil = time.Now().Add(reviewFrameRefreshWindow)
	}
	a.notifyReview()
}

func (a *app) reviewVideoSurface(heightVal *ui.Memo[float32]) {
	a.reviewVideoSurfaceBox(heightVal).Style(s.Width(s.Fill))
}

func (a *app) reviewVideoSurfaceBox(heightVal *ui.Memo[float32]) ui.Element {
	var onRightClick func(ui.PointerEvent)
	surface := ui.Box().Style(
		s.Height(func() s.Length { return s.Px(heightVal.Get()) }),
		s.NoShrink(true), s.Align(s.Center), s.Justify(s.Center), s.Background(sunbeam.Substrate),
	)
	surface.Children(func() {
		onRightClick = a.attachVideoContextMenu(surface)
		ui.Dynamic(func() {
			_ = a.sig.review.Get()
			a.reviewVideoContent(onRightClick)
		})
	})
	return surface
}

func (a *app) reviewVideoContent(onRightClick func(ui.PointerEvent)) {
	r := &a.review
	p := &r.preview
	switch {
	case r.selected.ID == "":
		reviewMuted(locales.ChooseRecording())
	case p.failed:
		reviewMuted(locales.CannotPreview())
	case p.player == nil:
		reviewMuted(locales.LoadingPreview())
	default:
		player := p.player
		a.reviewVideoErrorWatch(player)
		a.reviewVideoRefreshEffect(player)
		a.reviewVideoClickTarget(player, onRightClick)
		ui.Video(player).Fit(ui.Contain).Key(r.selected.ID).Style(
			s.Position(s.Absolute), s.Top(0), s.Right(0), s.Bottom(0), s.Left(0),
		).IgnoreInput(true)
		ui.Show(func() bool { return player.Err() == nil && !player.Ready() }, func() {
			reviewMuted(locales.LoadingPreview())
		})
	}
}

func (a *app) reviewVideoErrorWatch(player *ui.VideoPlayer) {
	p := &a.review.preview
	ui.Watch(func() bool { return player.Err() != nil }, func(failed, _ bool) {
		if failed && p.player == player {
			p.close()
			p.failed = true
			a.notifyReview()
		}
	})
}

func (a *app) reviewVideoRefreshEffect(player *ui.VideoPlayer) {
	c, p := ui.Current(), &a.review.preview
	var cancel func()
	stop := func() {
		if cancel != nil {
			cancel()
			cancel = nil
		}
	}
	var tick func()
	tick = func() {
		cancel = nil
		if a.closed || p.player != player {
			return
		}
		if d := previewRefreshDelay(player, p.refreshUntil, c.Now()); d > 0 {
			cancel = c.After(d, tick)
		}
		a.notifyPlayback()
	}
	ui.OnCleanup(stop)
	ui.Effect(func() {
		_ = a.sig.playback.Get()
		if !player.IsPlaying() && !c.Now().Before(p.refreshUntil) {
			stop()
			return
		}
		if d := previewRefreshDelay(player, p.refreshUntil, c.Now()); cancel == nil && d > 0 {
			cancel = c.After(d, tick)
		}
	})
}

func previewRefreshDelay(player *ui.VideoPlayer, refreshUntil, now time.Time) time.Duration {
	if player.Playing() {
		return reviewFrameRefreshInterval
	}
	if remaining := refreshUntil.Sub(now); remaining > 0 {
		return min(reviewFrameRefreshInterval, remaining)
	}
	return 0
}

func (a *app) reviewVideoClickTarget(player *ui.VideoPlayer, onRightClick func(ui.PointerEvent)) ui.Element {
	target := ui.ButtonBase().Role(ui.RoleButton).Style(
		s.Cursor(s.CursorPointer),
		s.Position(s.Absolute), s.Top(0), s.Right(0), s.Bottom(0), s.Left(0),
	)
	target.OnClick(func() { a.toggleReviewVideo(player) })
	if onRightClick != nil {
		target.OnPointer(onRightClick)
	}
	return target.Label(func() string {
		if player.IsPlaying() {
			return locales.Pause()
		}
		return locales.Play()
	})
}

func (a *app) toggleReviewVideo(player *ui.VideoPlayer) {
	if player.Playing() {
		player.Pause()
	} else {
		a.player.stop()
		player.Play()
	}
	a.notifyPlayback()
	a.notifyMap3D()
}

func (a *app) reviewTimelineProps(now time.Time) reviewTimelineProps {
	if a.usesIndependentMap3DTimeline(now) {
		return a.map3dIndependentTimelineProps()
	}
	return a.videoReviewTimelineProps()
}

func (a *app) usesIndependentMap3DTimeline(now time.Time) bool {
	m := &a.review.map3d
	if m.mode == map3dModeVideo || m.loaded == nil {
		return false
	}
	_, aligned := a.currentMap3DClockState(now)
	return !aligned
}

func (a *app) map3dIndependentTimelineProps() reviewTimelineProps {
	m := &a.review.map3d
	duration := a.activeMap3DDuration()
	var phases []timelineSpan
	var markers []timelineMarker
	var teamLanes []timelineLane
	if m.loaded != nil && m.loaded.replay != nil && duration > 0 {
		phases = extractZonePhaseSpans(m.loaded.replay.Zones, m.loaded.replay.Match.Start, duration)
		markers = extractReplayTimelineMarkers(m.loaded.replay, m.loaded.playerID, duration)
		teamLanes = extractTeamTimelineLanes(m.loaded.replay, m.loaded.playerID, duration)
	}
	return reviewTimelineProps{
		Duration: duration, Position: clampMatchTime(m.clock.position, duration),
		Phases: phases, Markers: markers, TeamLanes: teamLanes,
		Playing: m.clock.playing, Ready: duration > 0, Busy: a.review.busy,
		TogglePlay: func(now time.Time) {
			m.clock.toggle(now)
			a.notifyPlayback()
			a.notifyMap3D()
		},
		Seek: func(target time.Duration) {
			m.clock.seek(target, duration)
			a.notifyPlayback()
			a.notifyMap3D()
		},
	}
}

func (a *app) videoReviewTimelineProps() reviewTimelineProps {
	r := &a.review
	props := reviewTimelineProps{Duration: r.data.Duration, Jump: a.playReview, Busy: r.busy}
	if p := r.preview.player; p != nil && p.Ready() && p.Err() == nil {
		props.Position, props.Playing, props.Ready = p.Position(), p.Playing(), true
		props.Seek = func(target time.Duration) {
			r.preview.seek(target)
			a.notifyPlayback()
			a.notifyMap3D()
		}
		props.TogglePlay = func(time.Time) { a.toggleReviewVideo(p) }
		if duration := p.Duration(); duration > 0 {
			props.Duration = duration
		}
	} else if r.preview.failed && r.loaded {
		props.Ready = true
	}
	props.Markers = buildMatchReviewMarkers(r.data.Events, props.Duration)
	return props
}
