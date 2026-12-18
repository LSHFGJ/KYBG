package pubgtelemetry

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"math"
	"slices"
	"strings"
)

func shortAccountHash(accountID string) string {
	sum := sha256.Sum256([]byte(accountID))
	return hex.EncodeToString(sum[:])[:12]
}

func evaluatePlayerAnomalies(p *TacticsPlayerState) []string {
	hsRatio := float64(p.HeadshotHits) / float64(max(1, p.TotalGunHits))
	var reasons []string
	if p.Kills >= 12 && hsRatio >= 0.65 {
		reasons = append(reasons, fmt.Sprintf("extreme_kills_hs(%d,%.2f)", p.Kills, hsRatio))
	}
	if p.LongHSKills >= 4 {
		reasons = append(reasons, fmt.Sprintf("long_hs_kills(%d)", p.LongHSKills))
	}
	if p.TotalDamage >= 2200.0 && hsRatio >= 0.55 {
		reasons = append(reasons, fmt.Sprintf("extreme_dmg_hs(%.0f,%.2f)", p.TotalDamage, hsRatio))
	}
	return reasons
}

// BuildHygieneReport audits squad distribution, bot ratio, and combat outliers.
func BuildHygieneReport(players map[string]*TacticsPlayerState, startTeams map[int]int) HygieneReport {
	bots := 0
	var flagged []FlaggedAccount
	for id, p := range players {
		if strings.HasPrefix(id, "ai.") {
			bots++
			continue
		}
		if reasons := evaluatePlayerAnomalies(p); len(reasons) > 0 {
			flagged = append(flagged, FlaggedAccount{
				AccountHash: shortAccountHash(id),
				TeamID:      p.TeamID,
				Reasons:     reasons,
			})
		}
	}
	slices.SortFunc(flagged, func(a, b FlaggedAccount) int {
		return strings.Compare(a.AccountHash, b.AccountHash)
	})
	return finalizeHygiene(len(players), bots, startTeams, flagged)
}

func finalizeHygiene(totalPlayers, bots int, startTeams map[int]int, flagged []FlaggedAccount) HygieneReport {
	nTeams := len(startTeams)
	fullTeams := 0
	for _, sz := range startTeams {
		if sz >= 3 {
			fullTeams++
		}
	}
	fullRatio := math.Round(float64(fullTeams)/float64(max(1, nTeams))*1000) / 1000
	malformed := !(nTeams >= 10 && nTeams <= 22 && fullRatio >= 0.70)
	botRatio := math.Round(float64(bots)/float64(max(1, totalPlayers))*10000) / 10000
	return HygieneReport{
		TotalPlayers:    totalPlayers,
		StartTeams:      nTeams,
		FullSquadRatio:  fullRatio,
		MalformedSquads: malformed,
		Bots:            bots,
		BotRatio:        botRatio,
		FlaggedAccounts: flagged,
		HasAnomaly:      len(flagged) > 0,
	}
}
