//go:build windows

package desktop

import (
	"context"
	"slices"
	"time"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo"
)

// The periodic scan catches changes outside this window, including removals.
const reviewCatalogInterval = 10 * time.Second

type reviewCatalogSource struct {
	demos string
	wake  <-chan struct{}
}

func (a *app) watchReviewCatalog(ctx context.Context, service *matchreview.Service, source reviewCatalogSource) {
	ticker := time.NewTicker(reviewCatalogInterval)
	defer ticker.Stop()
	var avatar reviewSteamAvatar
	for ctx.Err() == nil {
		recordings, err := service.Recordings()
		if err == nil {
			recordings = matchRecordings(recordings)
		}
		owners := matchsignal.ScanReplayOwners(ctx, source.demos)
		avatar = readReviewSteamAvatar(avatar)
		currentAvatar := avatar
		mygo.RunOnMain(func() {
			if ctx.Err() == nil && !a.closed {
				a.updateReviewAccountSources(owners, currentAvatar)
				a.updateReviewCatalog(recordings, err)
			}
		})
		select {
		case <-ctx.Done():
			return
		case <-source.wake:
		case <-ticker.C:
		}
	}
}

func (a *app) updateReviewAccountSources(owners []matchsignal.ReplayOwner, avatar reviewSteamAvatar) {
	accounts := &a.reviewAccounts
	if slices.Equal(accounts.owners, owners) && accounts.steam.steamID == avatar.steamID &&
		accounts.steam.ownerHash == avatar.ownerHash && accounts.steam.bitmap == avatar.bitmap {
		return
	}
	previous := accounts.defaultPlayer(a.review.selected)
	accounts.owners = owners
	a.review.autoImportOwners = indexReviewMatchOwners(owners)
	accounts.steam = avatar
	if accounts.active == "" {
		accounts.active = accounts.preferredDiscoveredPlayer()
	}
	a.updateReviewDefaultPlayer(previous)
	a.window.Invalidate()
}

func (a *app) updateReviewCatalog(recordings []recordinglibrary.Recording, err error) {
	r := &a.review
	message := ""
	if err != nil {
		message = reviewErrorMessage(err)
	}
	if message != r.catalogError {
		r.catalogError = message
		a.window.Invalidate()
	}
	if err == nil {
		r.catalogRecordings = recordings
	}
	a.refreshReviewRecordings()
	a.queueReviewAutoImport()
}

func (a *app) refreshReviewRecordings() {
	r := &a.review
	if r.busy {
		return
	}
	accounts := &a.reviewAccounts
	recordings := recordingsForReviewPlayer(r.catalogRecordings, accounts.owners, accounts.active)
	if !slices.Equal(r.recordings, recordings) {
		a.applyReviewRecordings(recordings)
		a.window.Invalidate()
	}
}
