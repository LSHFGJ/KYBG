//go:build windows

package desktop

import (
	"errors"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo"
)

type reviewState struct {
	open, busy                     bool
	service                        *matchreview.Service
	recordings                     []recordinglibrary.Recording
	selected                       recordinglibrary.Recording
	data                           matchreview.Review
	loaded                         bool
	initialSelection               bool
	message, path, matchID, player string
	root                           string
	anchorID                       [2]string
	anchorPosition                 [2]string
	recordingPage, eventPage       int
}

func (a *app) openReview() {
	a.review = reviewState{open: true}
	config, err := a.automaticConfig()
	if err != nil {
		a.review.message = "Could not locate the recordings folder."
		return
	}
	a.review.root = config.RecordingDir
	a.review.service = matchreview.New(config.RecordingDir)
	a.refreshReviewRecordings()
}

func (a *app) reviewWork(work func() (func(), error)) {
	a.review.busy = true
	a.review.message = "Working..."
	go func() {
		apply, err := work()
		mygo.RunOnMain(func() {
			if a.closed || !a.review.open {
				return
			}
			a.review.busy = false
			a.review.message = ""
			if err != nil {
				a.review.message = reviewErrorMessage(err)
			} else if apply != nil {
				apply()
			}
			a.window.Invalidate()
		})
	}()
}

func (a *app) refreshReviewRecordings() {
	service := a.review.service
	if service == nil {
		return
	}
	a.reviewWork(func() (func(), error) {
		recordings, err := service.Recordings()
		return func() {
			a.review.recordings = recordings
			a.review.recordingPage = 0
			if !a.review.initialSelection {
				a.review.initialSelection = true
				matches := matchRecordings(recordings)
				if len(matches) > 0 {
					a.selectReviewRecording(matches[0])
				}
			}
		}, err
	})
}

func (a *app) selectReviewRecording(recording recordinglibrary.Recording) {
	r := &a.review
	r.selected, r.data, r.loaded = recording, matchreview.Review{}, false
	r.path, r.matchID, r.player = "", "", ""
	r.anchorID, r.anchorPosition = [2]string{}, [2]string{}
	r.eventPage = 0
	service := r.service
	a.reviewWork(func() (func(), error) {
		data, err := service.Load(recording.ID)
		if errors.Is(err, matchreview.ErrNotImported) {
			return func() {
				a.review.message = "No telemetry imported yet. Choose a source and enter the exact PUBG player name."
			}, nil
		}
		return func() { a.setReviewData(data) }, err
	})
}

func (a *app) setReviewData(data matchreview.Review) {
	r := &a.review
	r.data, r.loaded, r.eventPage = data, true, 0
	r.player = data.Player
	r.anchorID, r.anchorPosition = [2]string{}, [2]string{}
	for i, anchor := range data.Anchors {
		if i == 2 {
			break
		}
		r.anchorID[i] = anchor.EventID
		r.anchorPosition[i] = formatReviewTime(anchor.Position)
	}
}

func (r *reviewState) useDetectedMatch() {
	if r.selected.MatchID != "" {
		r.matchID = r.selected.MatchID
		r.path = ""
	}
}

func (a *app) importReview(local bool) {
	r := &a.review
	source := matchreview.ImportSource{Player: r.player}
	if local {
		source.Path = r.path
	} else {
		source.MatchID = r.matchID
	}
	if err := validateReviewSource(source); err != nil {
		r.message = err.Error()
		return
	}
	service, id, ctx := r.service, r.selected.ID, a.ctx
	a.reviewWork(func() (func(), error) {
		data, err := service.Import(ctx, id, source)
		return func() {
			a.setReviewData(data)
			if data.Automatic {
				a.review.message = "Telemetry imported and aligned to the recording clock."
			} else {
				a.review.message = "Telemetry imported. Choose two visible events to align the video."
			}
		}, err
	})
	if !local {
		r.message = "Fetching official telemetry. This may take a while..."
		a.window.Invalidate()
	}
}

func (a *app) alignReview() {
	r := &a.review
	anchors, err := reviewAnchors(r.anchorID, r.anchorPosition)
	if err != nil {
		r.message = err.Error()
		return
	}
	service, id := r.service, r.selected.ID
	a.reviewWork(func() (func(), error) {
		data, err := service.Align(id, anchors)
		return func() { a.setReviewData(data); a.review.message = "Alignment saved." }, err
	})
}

func (a *app) playReview(eventID string) {
	service, id, root, ctx := a.review.service, a.review.selected.ID, a.review.root, a.ctx
	a.reviewWork(func() (func(), error) {
		seek, err := service.Position(id, eventID)
		if err != nil {
			return nil, err
		}
		target := reviewPlaybackTarget{id: id, root: root, position: seek.Position}
		return nil, a.player.start(ctx, target, func() {
			mygo.RunOnMain(func() {
				if !a.closed && a.review.open && a.review.service == service && a.review.selected.ID == id {
					a.review.message = "Review playback stopped unexpectedly. Check the recording and try again."
					a.window.Invalidate()
				}
			})
		})
	})
}
