//go:build windows

package desktop

import (
	"context"
	"errors"
	"os"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
)

const (
	reviewAccountAPIKeyEnv    = "KYBG_PUBG_API_KEY"
	reviewAccountCheckTimeout = 12 * time.Second
)

type reviewAccountCheck struct {
	cancel context.CancelFunc
}

func (a *app) saveReviewAccount() {
	r := &a.review
	player := strings.TrimSpace(r.accountDraft)
	if player == "" || r.busy || r.accountCheck != nil {
		return
	}
	if containsReviewProfile(a.reviewAccounts.profiles(), player) {
		r.accountError = locales.ReviewAccountAlreadyAdded()
		a.notifyReview()
		return
	}
	apiKey := strings.TrimSpace(os.Getenv(reviewAccountAPIKeyEnv))
	if apiKey == "" {
		r.accountMessage = locales.ReviewAccountAPIKeyRequired()
		a.notifyReview()
		return
	}

	ctx, cancel := context.WithTimeout(r.ctx, reviewAccountCheckTimeout)
	check := &reviewAccountCheck{cancel: cancel}
	r.accountCheck = check
	r.accountMessage = locales.CheckingReviewAccount()
	a.notifyReview()
	go func() {
		defer cancel()
		player, err := pubgapi.LookupSteamPlayer(ctx, apiKey, player)
		a.postUI(func() {
			a.finishReviewAccountCheck(check, player, err)
		})
	}()
}

func (r *reviewState) cancelAccountCheck() {
	if r.accountCheck != nil {
		r.accountCheck.cancel()
		r.accountCheck = nil
	}
}

func (a *app) finishReviewAccountCheck(check *reviewAccountCheck, player string, err error) {
	r := &a.review
	if a.closed || r.accountCheck != check || !r.accountDialog {
		return
	}
	r.accountCheck = nil
	r.accountMessage = ""
	defer func() {
		a.notifyCatalog()
		a.notifyReview()
	}()
	accounts := &a.reviewAccounts

	switch {
	case errors.Is(err, pubgapi.ErrPlayerNotFound):
		r.accountError = locales.ReviewAccountNotFound()
	case err != nil:
		r.accountMessage = reviewAccountLookupError(err)
	case containsReviewProfile(accounts.profiles(), player):
		r.accountError = locales.ReviewAccountAlreadyAdded()
	default:
		accounts.manual = append(accounts.manual, player)
		a.selectReviewAccount(player)
		r.accountDialog = false
	}
}

func reviewAccountLookupError(err error) string {
	switch {
	case errors.Is(err, pubgapi.ErrPlayerUnauthorized):
		return locales.ReviewAccountAuthorizationFailed()
	case errors.Is(err, pubgapi.ErrRateLimited):
		return locales.ErrorRateLimit()
	default:
		return locales.ReviewAccountLookupFailed()
	}
}
