// Package pubgtelemetry implements bounded streaming parsing for official PUBG Steam telemetry JSON arrays.
package pubgtelemetry

import "time"

// Kind identifies a normalized combat timeline event type.
type Kind string

const (
	// Knock represents a player entering the downed-but-not-out state (LogPlayerMakeGroggy).
	Knock Kind = "knock"
	// Kill represents a player elimination (LogPlayerKill or LogPlayerKillV2).
	Kill Kind = "kill"
	// Landing represents a player parachute landing (LogParachuteLanding).
	Landing Kind = "landing"
)

// Player identifies a match participant with exact account ID and display name.
type Player struct {
	ID   string
	Name string
}

// Event represents a normalized combat timeline entry.
type Event struct {
	At       time.Time
	Kind     Kind
	Attacker Player
	Victim   Player
	Knocker  Player
	Finisher Player
}

// Match contains normalized metadata, participants, and combat timeline events for a match.
type Match struct {
	ID      string
	Map     string
	Start   time.Time
	End     time.Time
	Players []Player
	Events  []Event
}
