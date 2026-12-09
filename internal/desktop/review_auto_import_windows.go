//go:build windows

package desktop

import (
	"errors"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo"
	"github.com/egoist/mygo/ui"
)

const (
	reviewAutoImportAttempts = 3
	reviewAutoImportDelay    = 30 * time.Second
)

type reviewAutoImport struct {
	player string
	runs   int
	err    error
	next   time.Time
}

func reviewAutoImportPlayer(recording recordinglibrary.Recording, owners map[string]reviewMatchOwner) string {
	id := pubgmatchid.Normalize(recording.MatchID)
	if !recording.Match || id == "" {
		return ""
	}
	owner := owners[id]
	if owner.conflict {
		return ""
	}
	return owner.player
}

func (a *app) queueReviewAutoImport() {
	r := &a.review
	if r.service == nil || r.ctx.Err() != nil || r.autoImportRunningID != "" {
		return
	}
	now := time.Now()
	if !r.loaded && a.tryReviewAutoImport(r.selected, now) {
		return
	}
	for _, recording := range r.catalogRecordings {
		if recording.ID != r.selected.ID && a.tryReviewAutoImport(recording, now) {
			return
		}
	}
}

func (a *app) tryReviewAutoImport(recording recordinglibrary.Recording, now time.Time) bool {
	player := reviewAutoImportPlayer(recording, a.review.autoImportOwners)
	if player == "" {
		return false
	}
	attempt := a.review.autoImports[recording.ID]
	if attempt.player == player && (attempt.err == nil || attempt.runs >= reviewAutoImportAttempts || now.Before(attempt.next)) {
		return false
	}
	a.startReviewAutoImport(recording.ID, player)
	return true
}

func (a *app) startReviewAutoImport(id, player string) {
	r := &a.review
	attempt := r.autoImports[id]
	if attempt.player != player {
		attempt = reviewAutoImport{player: player}
	}
	attempt.runs++
	attempt.err = nil
	if r.autoImports == nil {
		r.autoImports = make(map[string]reviewAutoImport)
	}
	r.autoImports[id] = attempt
	r.autoImportRunningID = id
	a.window.Invalidate()
	ctx, service := r.ctx, r.service
	go func() {
		data, err := service.ImportDetected(ctx, id, player)
		if errors.Is(err, recordinglibrary.ErrReviewChanged) {
			data, err = service.Load(id)
		}
		mygo.RunOnMain(func() {
			if a.closed || ctx.Err() != nil {
				return
			}
			r.autoImportRunningID = ""
			attempt.err = err
			attempt.next = time.Now().Add(time.Duration(attempt.runs) * reviewAutoImportDelay)
			r.autoImports[id] = attempt
			if err == nil && r.selected.ID == id && !r.loaded {
				a.setReviewData(data)
			}
			a.window.Invalidate()
			a.queueReviewAutoImport()
		})
	}()
}

func (a *app) reviewAutoImportMessage() string {
	r := &a.review
	if r.selected.ID == "" || r.loaded || pubgmatchid.Normalize(r.selected.MatchID) == "" {
		return ""
	}
	if r.autoImportRunningID == r.selected.ID {
		return locales.TelemetryFetching()
	}
	if err := r.autoImports[r.selected.ID].err; err != nil {
		return reviewErrorMessage(err)
	}
	player := reviewAutoImportPlayer(r.selected, r.autoImportOwners)
	if player == "" {
		return locales.TelemetryWaitingForPlayer()
	}
	return locales.TelemetryQueued()
}

func (a *app) reviewAutoImportRetry(c *ui.Context) bool {
	r := &a.review
	id := r.selected.ID
	attempt := r.autoImports[id]
	if r.loaded || attempt.err == nil {
		return false
	}
	player := reviewAutoImportPlayer(r.selected, r.autoImportOwners)
	if sunbeam.GhostButton(c, locales.RetryTelemetry()).
		Disabled(r.busy || r.autoImportRunningID != "" || player == "").Clicked() {
		delete(r.autoImports, id)
		a.startReviewAutoImport(id, player)
	}
	return true
}
