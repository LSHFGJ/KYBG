//go:build windows

package desktop

import (
	"context"
	"errors"
	"path/filepath"
	"time"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo"
	"github.com/egoist/mygo/ui"
)

type reviewState struct {
	calibrationOpen                bool
	alignmentOpen                  bool
	importMenu, importOpen         bool
	importLocal                    bool
	busy, settingsOpen             bool
	settingsTab                    int
	accountMenu, accountDialog     bool
	removeAccountOpen              bool
	accountToRemove                string
	accountDraft                   string
	accountError                   string
	accountMessage                 string
	accountCheck                   *reviewAccountCheck
	ctx                            context.Context
	cancel                         context.CancelFunc
	preview                        reviewPreview
	table                          reviewTableState
	summaries                      map[string]pubgapi.MatchSummary
	summarySources                 map[string]reviewSummarySource
	historyWidth                   float32
	service                        *matchreview.Service
	catalogWake                    chan struct{}
	catalogError                   string
	catalogRecordings              []recordinglibrary.Recording
	autoImportOwners               map[string]reviewMatchOwner
	autoImports                    map[string]reviewAutoImport
	autoImportRunningID            string
	recordings                     []recordinglibrary.Recording
	selected                       recordinglibrary.Recording
	data                           matchreview.Review
	loaded                         bool
	message, path, matchID, player string
	root                           string
	anchorID                       [2]string
	anchorPosition                 [2]string
	eventPage                      int
	recorderStatusOpen             bool
	recorderStatusBounds           ui.Rect
	titleNoticeOpen                bool
	titleNoticeBounds              ui.Rect
	importMenuBounds               ui.Rect
	accountMenuBounds              ui.Rect
	timeline                       reviewTimelineState
	map3d                          map3dState
}

func (a *app) openReview() {
	ctx, cancel := context.WithCancel(a.ctx)
	a.review = reviewState{ctx: ctx, cancel: cancel, map3d: newMap3DState()}
	config, err := a.automaticConfig()
	if err != nil {
		a.review.message = locales.RecordingFolderError()
		return
	}
	a.review.root = config.RecordingDir
	a.review.service = matchreview.New(config.RecordingDir)
	a.review.catalogWake = make(chan struct{}, 1)
	go a.watchReviewCatalog(ctx, a.review.service, reviewCatalogSource{config.DemosDir, a.review.catalogWake})
}

func (a *app) closeReview() {
	r := &a.review
	if r.cancel != nil {
		r.cancel()
	}
	r.map3d.close()
	r.preview.close()
	a.player.stop()
	*r = reviewState{}
}

func (a *app) reviewWork(work func() (func(), error)) {
	ctx, selectedID := a.review.ctx, a.review.selected.ID
	a.review.busy = true
	a.review.message = locales.Working()
	go func() {
		apply, err := work()
		mygo.RunOnMain(func() {
			if a.closed || ctx.Err() != nil {
				return
			}
			a.review.busy = false
			a.review.message = ""
			defer a.refreshReviewRecordings()
			a.window.Invalidate()
			if a.review.selected.ID != selectedID {
				return
			}
			if err != nil {
				a.review.message = reviewErrorMessage(err)
			} else if apply != nil {
				apply()
			}
		})
	}()
}

func (a *app) applyReviewRecordings(recordings []recordinglibrary.Recording) {
	r := &a.review
	r.recordings = recordings
	for _, recording := range recordings {
		if recording.ID == r.selected.ID {
			r.selected = recording
			return
		}
	}
	if len(recordings) > 0 {
		a.selectReviewRecording(recordings[0])
		return
	}
	r.preview.close()
	a.player.stop()
	r.map3d.onRecordingChanged()
	r.timeline.reset()
	r.selected, r.data, r.loaded = recordinglibrary.Recording{}, matchreview.Review{}, false
	r.importMenu, r.importOpen, r.alignmentOpen = false, false, false
}

func (a *app) selectReviewRecording(recording recordinglibrary.Recording) {
	r := &a.review
	a.player.stop()
	r.selected, r.data, r.loaded = recording, matchreview.Review{}, false
	r.importMenu, r.importOpen, r.alignmentOpen = false, false, false
	r.path, r.matchID, r.player = "", "", a.reviewAccounts.defaultPlayer(recording)
	r.anchorID, r.anchorPosition = [2]string{}, [2]string{}
	r.eventPage, r.calibrationOpen = 0, false
	r.map3d.onRecordingChanged()
	r.timeline.reset()
	if r.map3d.mode != map3dModeVideo {
		a.ensureMap3DReplay()
		a.ensureMap3DWorld()
	}
	a.loadReviewPreview()
	service := r.service
	a.reviewWork(func() (func(), error) {
		data, err := service.Load(recording.ID)
		if errors.Is(err, matchreview.ErrNotImported) {
			return nil, nil
		}
		return func() { a.setReviewData(data) }, err
	})
	a.queueReviewAutoImport()
}

func (a *app) setReviewData(data matchreview.Review) {
	r := &a.review
	r.data, r.loaded, r.eventPage = data, true, 0
	r.player = data.Player
	a.loadReviewSummary(data)
	r.anchorID, r.anchorPosition = [2]string{}, [2]string{}
	for i, anchor := range data.Anchors {
		if i == 2 {
			break
		}
		r.anchorID[i] = anchor.EventID
		r.anchorPosition[i] = formatReviewTime(anchor.Position)
	}
	if r.map3d.mode != map3dModeVideo {
		a.ensureMap3DReplay()
		a.ensureMap3DWorld()
	}
}

func (a *app) canImportReview() bool {
	return a.review.selected.ID != "" && matchreview.CanImportManually(a.review.selected)
}

func (a *app) importReview(local bool) {
	r := &a.review
	if r.busy || !a.canImportReview() {
		return
	}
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
	service, id, ctx := r.service, r.selected.ID, r.ctx
	localPath := ""
	if local {
		localPath = filepath.Clean(source.Path)
	}
	a.reviewWork(func() (func(), error) {
		data, err := service.ImportManual(ctx, id, source)
		return func() {
			if local && a.map3dCfg.recordTelemetryPath(id, localPath) {
				_ = saveMap3DConfig(a.map3dCfg)
				a.invalidateMap3DReplay(id)
			}
			a.setReviewData(data)
			a.review.importOpen = false
			if reviewAutomaticallyAligned(data) {
				a.review.message = locales.TelemetryImportedAligned()
			} else {
				a.review.message = locales.TelemetryImported()
			}
		}, err
	})
	if !local {
		r.message = locales.TelemetryFetching()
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
		return func() { a.setReviewData(data); a.review.message = locales.SavedAlignment() }, err
	})
}

func (a *app) playReview(eventID string) {
	r := &a.review
	service, id := r.service, r.selected.ID
	a.reviewWork(func() (func(), error) {
		seek, err := service.Position(id, eventID)
		if err != nil {
			return nil, err
		}
		return func() {
			p := a.review.preview.player
			if p != nil && p.Ready() && p.Err() == nil {
				a.player.stop()
				a.review.preview.seek(seek.Position)
			} else {
				a.openSeparateReview(seek.Position)
			}
		}, nil
	})
}

func (a *app) openSeparateReview(position time.Duration) {
	r := &a.review
	ctx := r.ctx
	target := reviewPlaybackTarget{id: r.selected.ID, root: r.root, position: position}
	a.reviewWork(func() (func(), error) {
		err := a.player.start(ctx, target, func() {
			mygo.RunOnMain(func() {
				if !a.closed && ctx.Err() == nil && a.review.selected.ID == target.id {
					a.review.message = locales.ReviewPlaybackStopped()
					a.window.Invalidate()
				}
			})
		})
		return nil, err
	})
}
