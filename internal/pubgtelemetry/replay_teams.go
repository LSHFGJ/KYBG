package pubgtelemetry

import "encoding/json"

func (b *replayBuilder) saveTeam(id string, team int) {
	if id != "" && team > 0 {
		b.Teams[id] = team
	}
}

func (b *replayBuilder) collectRosterTeams(raw []byte) error {
	var event struct {
		Characters []struct {
			Character json.RawMessage `json:"character"`
			AccountID string          `json:"accountId"`
			TeamID    int             `json:"teamId"`
		} `json:"characters"`
	}
	if err := json.Unmarshal(raw, &event); err != nil {
		return err
	}
	for _, entry := range event.Characters {
		id, team := entry.AccountID, entry.TeamID
		if len(entry.Character) > 0 {
			var wrapped struct {
				AccountID string `json:"accountId"`
				TeamID    int    `json:"teamId"`
			}
			if err := json.Unmarshal(entry.Character, &wrapped); err != nil {
				return err
			}
			id = wrapped.AccountID
			if wrapped.TeamID > 0 {
				team = wrapped.TeamID
			}
		}
		b.saveTeam(id, team)
	}
	return nil
}

func isRosterEvent(name string) bool { return name == eventMatchStart || name == eventMatchEnd }
