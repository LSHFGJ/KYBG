package matchreview

import (
	"slices"
	"strconv"
	"strings"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

func selectPlayer(players []pubgtelemetry.Player, name string) (pubgtelemetry.Player, error) {
	name = strings.TrimSpace(name)
	var match pubgtelemetry.Player
	for _, player := range players {
		if player.ID == "" || name == "" || !strings.EqualFold(player.Name, name) {
			continue
		}
		if match.ID != "" && player.ID != match.ID {
			return pubgtelemetry.Player{}, ErrPlayer
		}
		match = player
	}
	if match.ID == "" {
		return pubgtelemetry.Player{}, ErrPlayer
	}
	return match, nil
}

func entriesFor(match pubgtelemetry.Match, player pubgtelemetry.Player) []savedEvent {
	entries := []savedEvent{{ID: "start", Label: "Match start", At: match.Start}}
	for _, event := range match.Events {
		if event.At.Before(match.Start) || event.At.After(match.End) {
			continue
		}
		label := eventLabel(event, player.ID)
		if label != "" {
			entries = append(entries, savedEvent{ID: strconv.Itoa(len(entries)), Label: label, At: event.At})
		}
	}
	slices.SortStableFunc(entries[1:], func(a, b savedEvent) int { return a.At.Compare(b.At) })
	return entries
}

func eventLabel(event pubgtelemetry.Event, playerID string) string {
	switch event.Kind {
	case pubgtelemetry.Landing:
		if event.Attacker.ID == playerID {
			return "Parachute landing"
		}
	case pubgtelemetry.Knock:
		return knockLabel(event, playerID)
	case pubgtelemetry.Kill:
		return killLabel(event, playerID)
	}
	return ""
}

func knockLabel(event pubgtelemetry.Event, playerID string) string {
	switch playerID {
	case event.Victim.ID:
		return "Knocked down by " + playerLabel(event.Attacker)
	case event.Attacker.ID:
		return "Knocked down " + playerLabel(event.Victim)
	default:
		return ""
	}
}

func killLabel(event pubgtelemetry.Event, playerID string) string {
	switch {
	case event.Victim.ID == playerID:
		return "Eliminated"
	case event.Attacker.ID == playerID && event.Finisher.ID == playerID:
		return "Kill and finish: " + playerLabel(event.Victim)
	case event.Attacker.ID == playerID:
		return "Kill credited: " + playerLabel(event.Victim)
	case event.Finisher.ID == playerID:
		return "Finished " + playerLabel(event.Victim)
	default:
		return ""
	}
}

func playerLabel(player pubgtelemetry.Player) string {
	if player.Name == "" {
		return "unknown player"
	}
	return player.Name
}
