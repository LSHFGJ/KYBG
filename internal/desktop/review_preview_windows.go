//go:build windows

package desktop

import (
	"context"
	"io"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo"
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
			mygo.RunOnMain(func() {
				if ctx.Err() == nil {
					a.review.preview.failed = true
					a.window.Invalidate()
				}
			})
			return
		}
		release := context.AfterFunc(ctx, func() { _ = lease.Close() })
		mygo.RunOnMain(func() {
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
	a.window.Invalidate()
}

func (a *app) reviewVideoSurface(c *ui.Context, height float32) {
	a.reviewVideoSurfaceBox(c, height).FillWidth()
}

func (a *app) reviewVideoSurfaceBox(c *ui.Context, height float32) ui.Element {
	r := &a.review
	p := &r.preview
	if p.player != nil && p.player.Err() != nil {
		p.close()
		p.failed = true
	}
	var surface ui.Element
	if p.player == nil {
		surface = ui.Box(c)
	} else {
		surface = a.reviewVideoClickTarget(c, p.player)
	}
	return surface.Height(height).Shrink(0).Center().Background(sunbeam.Substrate).Children(func() {
		a.reviewVideoContent(c)
	})
}

func (a *app) reviewVideoContent(c *ui.Context) {
	r := &a.review
	p := &r.preview
	if p.player != nil {
		if remaining := p.refreshUntil.Sub(c.Now()); remaining > 0 {
			c.After(min(reviewFrameRefreshInterval, remaining))
		}
		ui.Video(c.Key(r.selected.ID), p.player).Absolute().Top(0).Right(0).Bottom(0).Left(0).
			Fit(ui.Contain).IgnoreInput(true)
	}
	switch {
	case r.selected.ID == "":
		reviewMuted(c, locales.ChooseRecording())
	case p.failed:
		reviewMuted(c, locales.CannotPreview())
	case p.player == nil || !p.player.Ready():
		reviewMuted(c, locales.LoadingPreview())
	}
}

func (a *app) reviewVideoClickTarget(c *ui.Context, player *ui.VideoPlayer) ui.Element {
	target := ui.ButtonBase(c).Role(ui.RoleButton).Cursor(ui.CursorPointer)
	if target.Clicked() {
		if player.Playing() {
			player.Pause()
		} else {
			a.player.stop()
			player.Play()
		}
	}
	label := locales.Play()
	if player.Playing() {
		label = locales.Pause()
	}
	return target.Label(label)
}

func (a *app) reviewOpenPlayerButton(c *ui.Context) {
	r := &a.review
	p := r.preview.player
	if sunbeam.GhostButton(c, locales.OpenSeparatePlayer()).Disabled(r.selected.ID == "" || r.busy).Clicked() {
		if p != nil {
			p.Pause()
		}
		a.openReviewInDefaultPlayer()
	}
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
	pos := clampMatchTime(m.clock.position, duration)
	var phases []timelineSpan
	var markers []timelineMarker
	var teamLanes []timelineLane
	if m.loaded != nil && m.loaded.replay != nil && duration > 0 {
		phases = extractZonePhaseSpans(m.loaded.replay.Zones, m.loaded.replay.Match.Start, duration)
		markers = extractReplayTimelineMarkers(m.loaded.replay, m.loaded.playerID, duration)
		teamLanes = extractTeamTimelineLanes(m.loaded.replay, m.loaded.playerID, duration)
	}
	return reviewTimelineProps{
		Duration:   duration,
		Position:   pos,
		Phases:     phases,
		Markers:    markers,
		TeamLanes:  teamLanes,
		Playing:    m.clock.playing,
		Ready:      duration > 0,
		Busy:       a.review.busy,
		ClockBadge: map3dMatchClockBadge,
		TogglePlay: func(now time.Time) {
			m.clock.toggle(now)
			a.window.Invalidate()
		},
		Seek: func(target time.Duration) {
			m.clock.seek(target, duration)
			a.window.Invalidate()
		},
	}
}

func (a *app) videoReviewTimelineProps() reviewTimelineProps {
	r := &a.review
	props := reviewTimelineProps{
		Duration: r.data.Duration,
		Jump:     a.playReview,
		Busy:     r.busy,
	}
	if p := r.preview.player; p != nil && p.Ready() && p.Err() == nil {
		props.Position = p.Position()
		props.Seek = r.preview.seek
		props.Playing = p.Playing()
		props.Ready = true
		props.TogglePlay = func(time.Time) {
			if p.Playing() {
				p.Pause()
			} else {
				a.player.stop()
				p.Play()
			}
			a.window.Invalidate()
		}
		if duration := p.Duration(); duration > 0 {
			props.Duration = duration
		}
	} else if r.preview.failed && r.loaded {
		props.Ready = true
	}
	props.Markers = buildMatchReviewMarkers(r.data.Events, props.Duration)
	return props
}
