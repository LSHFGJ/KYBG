//go:build windows

package desktop

import (
	"testing"

	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/egoist/mygo/ui"
)

func TestReviewAvatarMatchesRecordedSteamAccount(t *testing.T) {
	bitmap := new(ui.Bitmap)
	accounts := reviewAccounts{
		owners: []matchsignal.ReplayOwner{
			{Player: "Other", SteamOwnerHash: "other"},
			{Player: "Current", SteamOwnerHash: "current"},
			{Player: "Unverified"},
		},
		steam: reviewSteamAvatar{steamID: "current-id", ownerHash: "current", bitmap: bitmap},
	}
	if got := accounts.preferredDiscoveredPlayer(); got != "Current" {
		t.Fatalf("expected the role matching the current Steam account, got %q", got)
	}
	if accounts.avatar("CURRENT") != bitmap || accounts.avatar("Other") != nil || accounts.avatar("Unverified") != nil {
		t.Fatal("only the matching replay owner should receive the current avatar")
	}
	accounts.steam.bitmap = nil
	if !accounts.matchesSteamOwner("Current") {
		t.Fatal("the Steam link should be shown even when the avatar cache is empty")
	}
	accounts.owners = append(accounts.owners, matchsignal.ReplayOwner{Player: "Current", SteamOwnerHash: "other"})
	if accounts.matchesSteamOwner("Current") {
		t.Fatal("conflicting recorded Steam owners should suppress automatic association")
	}
	accounts.steam = reviewSteamAvatar{steamID: "other-id", ownerHash: "other", bitmap: bitmap}
	if accounts.avatar("Other") != bitmap || accounts.avatar("Current") != nil {
		t.Fatal("Switching Steam accounts should only attach the avatar to the new verified owner")
	}
}

func TestReviewAccountRemovalRequiresManualSource(t *testing.T) {
	a := app{reviewAccounts: reviewAccounts{
		manual: []string{"Manual", "PreviouslyManual"},
		owners: []matchsignal.ReplayOwner{
			{Player: "Discovered", SteamOwnerHash: "steam"},
			{Player: "previouslymanual"},
		},
		active: "Discovered",
	}}
	for _, player := range []string{"Discovered", "PreviouslyManual", "Missing"} {
		if a.reviewAccounts.canRemove(player) {
			t.Fatalf("unexpected removal option for %q", player)
		}
		a.removeReviewAccount(player)
	}
	if a.reviewAccounts.active != "Discovered" || len(a.reviewAccounts.profiles()) != 3 {
		t.Fatal("removal attempt changed an automatically discovered account")
	}
	if !a.reviewAccounts.canRemove("manual") {
		t.Fatal("a manual account without a matching replay should be removable")
	}
	a.removeReviewAccount("manual")
	if containsReviewProfile(a.reviewAccounts.profiles(), "Manual") {
		t.Fatal("manual account should be removed")
	}
}

func TestReviewAccountsIsEmpty(t *testing.T) {
	if !(&reviewAccounts{}).isEmpty() {
		t.Fatal("zero-value accounts should be empty")
	}
	if (&reviewAccounts{showAll: true}).isEmpty() {
		t.Fatal("showAll mode should not be empty")
	}
	if (&reviewAccounts{active: "Player"}).isEmpty() {
		t.Fatal("active account should not be empty")
	}
	if (&reviewAccounts{manual: []string{"Player"}}).isEmpty() {
		t.Fatal("manual profile should not be empty")
	}
	if (&reviewAccounts{owners: []matchsignal.ReplayOwner{{Player: "Player"}}}).isEmpty() {
		t.Fatal("discovered owner should not be empty")
	}
}
