//go:build windows

package desktop

import (
	"slices"
	"strings"

	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo/ui"
)

type reviewAccounts struct {
	manual  []string
	owners  []matchsignal.ReplayOwner
	active  string
	steam   reviewSteamAvatar
	showAll bool
}

func (a *reviewAccounts) isEmpty() bool {
	return !a.showAll && a.active == "" && len(a.profiles()) == 0
}

func (a *reviewAccounts) history(recordings []recordinglibrary.Recording) []recordinglibrary.Recording {
	if a.showAll {
		return recordings
	}
	return recordingsForReviewPlayer(recordings, a.owners, a.active)
}

func (a *reviewAccounts) avatar(player string) *ui.Bitmap {
	if a.matchesSteamOwner(player) {
		return a.steam.bitmap
	}
	return nil
}

func (a *reviewAccounts) matchesSteamOwner(player string) bool {
	if a.steam.ownerHash == "" {
		return false
	}
	found := false
	for _, owner := range a.owners {
		if owner.SteamOwnerHash == "" || !strings.EqualFold(owner.Player, player) {
			continue
		}
		if owner.SteamOwnerHash != a.steam.ownerHash {
			return false
		}
		found = true
	}
	return found
}

func (a *reviewAccounts) preferredDiscoveredPlayer() string {
	for _, owner := range a.owners {
		if a.matchesSteamOwner(owner.Player) {
			return owner.Player
		}
	}
	if len(a.owners) > 0 {
		return a.owners[0].Player
	}
	return ""
}

func (a *reviewAccounts) replayNickname(player string) string {
	for _, owner := range a.owners {
		if strings.EqualFold(owner.Player, player) {
			return owner.Player
		}
	}
	return ""
}

func containsReviewProfile(profiles []string, player string) bool {
	return slices.ContainsFunc(profiles, func(name string) bool { return strings.EqualFold(name, player) })
}

func (a *reviewAccounts) profiles() []string {
	names := slices.Clone(a.manual)
	for _, owner := range a.owners {
		if !containsReviewProfile(names, owner.Player) {
			names = append(names, owner.Player)
		}
	}
	if a.active != "" && !containsReviewProfile(names, a.active) {
		names = append(names, a.active)
	}
	return names
}

func (a *reviewAccounts) defaultPlayer(recording recordinglibrary.Recording) string {
	if recording.MatchID != "" {
		for _, owner := range a.owners {
			if owner.MatchID == recording.MatchID {
				return owner.Player
			}
		}
	}
	return a.active
}

func (a *reviewAccounts) canRemove(player string) bool {
	return containsReviewProfile(a.manual, player) && a.replayNickname(player) == ""
}

func (a *app) removeReviewAccount(player string) {
	accounts := &a.reviewAccounts
	if !accounts.canRemove(player) {
		return
	}
	accounts.manual = slices.DeleteFunc(accounts.manual, func(name string) bool { return strings.EqualFold(name, player) })
	a.review.accountMenu = false
	if strings.EqualFold(player, accounts.active) {
		accounts.active = ""
		next := accounts.preferredDiscoveredPlayer()
		if next == "" && len(accounts.manual) > 0 {
			next = accounts.manual[0]
		}
		a.setReviewAccount(next)
	}
}

func (a *app) selectReviewAccount(player string) {
	a.reviewAccounts.showAll = false
	a.setReviewAccount(player)
}

func (a *app) setReviewAccount(player string) {
	previous := a.reviewAccounts.defaultPlayer(a.review.selected)
	a.reviewAccounts.active = player
	a.updateReviewDefaultPlayer(previous)
	a.refreshReviewRecordings()
}

func (a *app) updateReviewDefaultPlayer(previous string) {
	r := &a.review
	if !r.loaded && (r.player == "" || r.player == previous) {
		r.player = a.reviewAccounts.defaultPlayer(r.selected)
	}
}
