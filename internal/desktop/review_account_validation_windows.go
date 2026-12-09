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
	"github.com/egoist/mygo"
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
		return
	}
	apiKey := strings.TrimSpace(os.Getenv(reviewAccountAPIKeyEnv))
	if apiKey == "" {
		r.accountMessage = locales.ReviewAccountAPIKeyRequired()
		return
	}

	ctx, cancel := context.WithTimeout(r.ctx, reviewAccountCheckTimeout)
	check := &reviewAccountCheck{cancel: cancel}
	r.accountCheck = check
	r.accountMessage = locales.CheckingReviewAccount()
	go func() {
		defer cancel()
		player, err := pubgapi.LookupSteamPlayer(ctx, apiKey, player)
		mygo.RunOnMain(func() {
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
	defer a.window.Invalidate()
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
