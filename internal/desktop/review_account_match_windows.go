//go:build windows

package desktop

import (
	"strings"

	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

type reviewMatchOwner struct {
	player   string
	conflict bool
}

// recordingsForReviewPlayer filters recordings to those attributed to player
// via a known PUBG match UUID in owners. When no player is selected, it
// returns recordings unchanged.
func recordingsForReviewPlayer(recordings []recordinglibrary.Recording, owners []matchsignal.ReplayOwner, player string) []recordinglibrary.Recording {
	target := strings.TrimSpace(player)
	if target == "" {
		return recordings
	}
	if len(recordings) == 0 || len(owners) == 0 {
		return nil
	}
	byMatch := indexReviewMatchOwners(owners)
	if len(byMatch) == 0 {
		return nil
	}
	var filtered []recordinglibrary.Recording
	for _, rec := range recordings {
		matchID := pubgmatchid.Normalize(strings.TrimSpace(rec.MatchID))
		if matchID == "" {
			continue
		}
		owner, ok := byMatch[matchID]
		if !ok || owner.conflict || !strings.EqualFold(owner.player, target) {
			continue
		}
		filtered = append(filtered, rec)
	}
	return filtered
}

func indexReviewMatchOwners(owners []matchsignal.ReplayOwner) map[string]reviewMatchOwner {
	byMatch := make(map[string]reviewMatchOwner, len(owners))
	for _, owner := range owners {
		matchID := pubgmatchid.Normalize(strings.TrimSpace(owner.MatchID))
		ownerPlayer := strings.TrimSpace(owner.Player)
		if matchID == "" || ownerPlayer == "" {
			continue
		}
		existing, exists := byMatch[matchID]
		if !exists {
			byMatch[matchID] = reviewMatchOwner{player: ownerPlayer}
			continue
		}
		if existing.conflict {
			continue
		}
		if !strings.EqualFold(existing.player, ownerPlayer) {
			existing.conflict = true
			existing.player = ""
			byMatch[matchID] = existing
		}
	}
	return byMatch
}
