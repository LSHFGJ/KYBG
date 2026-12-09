//go:build windows

package desktop

import (
	"testing"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
)

func TestDuplicateReviewAccountPrecedesOnlineCheck(t *testing.T) {
	t.Setenv(reviewAccountAPIKeyEnv, "")
	a := app{
		review:         reviewState{accountDraft: "  fixtureplayer  "},
		reviewAccounts: reviewAccounts{owners: []matchsignal.ReplayOwner{{Player: "FixturePlayer"}}},
	}
	a.saveReviewAccount()
	if a.review.accountError != locales.ReviewAccountAlreadyAdded() || a.review.accountMessage != "" {
		t.Fatal("expected only a duplicate-account error")
	}
}

func TestReviewAccountCannotBeSavedWithoutOnlineCheck(t *testing.T) {
	t.Setenv(reviewAccountAPIKeyEnv, "")
	a := app{review: reviewState{accountDraft: "a", accountDialog: true}}
	a.saveReviewAccount()
	if a.review.accountError != "" || a.review.accountMessage != locales.ReviewAccountAPIKeyRequired() {
		t.Fatal("expected the missing-key message without a nickname format check")
	}
	if len(a.reviewAccounts.manual) != 0 || !a.review.accountDialog {
		t.Fatal("an unverified account was added")
	}
}
