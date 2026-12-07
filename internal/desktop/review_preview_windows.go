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

func (a *app) reviewVideoSurface(c *ui.Context) {
	r := &a.review
	p := &r.preview
	if p.player != nil && p.player.Err() != nil {
		p.close()
		p.failed = true
	}
	if p.player != nil {
		if remaining := p.refreshUntil.Sub(c.Now()); remaining > 0 {
			c.After(min(reviewFrameRefreshInterval, remaining))
		}
		ui.Video(c.Key(r.selected.ID), p.player).Absolute().Top(0).Right(0).Bottom(0).Left(0).Fit(ui.Contain)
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

func (a *app) reviewPlaybackControls(c *ui.Context) {
	r := &a.review
	p := r.preview.player
	if r.selected.ID == "" {
		return
	}
	label := locales.Play()
	playing := p != nil && p.Playing()
	if playing {
		label = locales.Pause()
	}
	if sunbeam.Button(c, label).Disabled(p == nil).Clicked() {
		if playing {
			p.Pause()
		} else {
			a.player.stop()
			p.Play()
		}
	}
	if sunbeam.GhostButton(c, locales.OpenSeparatePlayer()).Disabled(r.busy).Clicked() {
		var position time.Duration
		if p != nil {
			position = p.Position()
			p.Pause()
		}
		a.openSeparateReview(position)
	}
}

func (a *app) reviewTimelineProps() reviewTimelineProps {
	r := &a.review
	props := reviewTimelineProps{Duration: r.data.Duration, Events: r.data.Events, Jump: a.playReview, Busy: r.busy}
	if p := r.preview.player; p != nil && p.Ready() && p.Err() == nil {
		props.Position, props.Seek, props.Ready = p.Position(), r.preview.seek, true
		if duration := p.Duration(); duration > 0 {
			props.Duration = duration
		}
	} else if r.preview.failed && r.loaded {
		props.Ready = true
	}
	return props
}
