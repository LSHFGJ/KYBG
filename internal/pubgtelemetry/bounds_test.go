package pubgtelemetry

import (
	"errors"
	"strings"
	"testing"
)

func TestParseRejectsInvalidInputsAndConflicts(t *testing.T) {
	cases := []struct {
		name  string
		input string
	}{
		{name: "empty", input: ""},
		{name: "non-array", input: `{"_T":"LogMatchStart"}`},
		{name: "empty-array", input: `[]`},
		{name: "truncated-array", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"}`},
		{name: "trailing-data", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}] {"extra":1}`},
		{name: "missing-start", input: `[{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "missing-end", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"}]`},
		{name: "end-before-start", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:10:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:00:00Z"}]`},
		{name: "conflicting-start-time", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchStart","_D":"2026-02-01T10:01:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "conflicting-start-map", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Desert_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "conflicting-end-time", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:11:00Z"}]`},
		{name: "conflicting-match-id", input: `[{"_T":"LogMatchDefinition","_D":"2026-02-01T09:59:00Z","MatchId":"m1"},{"_T":"LogMatchDefinition","_D":"2026-02-01T09:59:01Z","MatchId":"m2"},{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "relative-timestamp", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "missing-map", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "null-element", input: `[null,{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "missing-type", input: `[{},{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "non-string-type", input: `[{"_T":123},{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "null-match-id", input: `[{"_T":"LogMatchDefinition","_D":"2026-02-01T09:59:00Z","MatchId":null},{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "non-string-match-id", input: `[{"_T":"LogMatchDefinition","_D":"2026-02-01T09:59:00Z","MatchId":42},{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "whitespace-match-id", input: `[{"_T":"LogMatchDefinition","_D":"2026-02-01T09:59:00Z","MatchId":"   "},{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "null-character-wrapper", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main","characters":[{"character":null}]},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "groggy-missing-victim", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogPlayerMakeGroggy","_D":"2026-02-01T10:01:00Z","attacker":null},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "groggy-half-attacker", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogPlayerMakeGroggy","_D":"2026-02-01T10:01:00Z","attacker":{"accountId":"account.1"},"victim":{"accountId":"account.2","name":"Two"}},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "killv2-missing-victim", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogPlayerKillV2","_D":"2026-02-01T10:01:00Z","killer":null,"victim":{"accountId":"account.2","name":""}},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "killv2-half-knocker", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogPlayerKillV2","_D":"2026-02-01T10:01:00Z","dBNOMaker":{"name":"OnlyName"},"victim":{"accountId":"account.2","name":"Two"}},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "landing-missing-character", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogParachuteLanding","_D":"2026-02-01T10:01:00Z","character":null},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "landing-empty-character", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogParachuteLanding","_D":"2026-02-01T10:01:00Z","character":{"accountId":"","name":""}},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
		{name: "landing-invalid-timestamp", input: `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main"},{"_T":"LogParachuteLanding","_D":"2026-02-01T10:01:00","character":{"accountId":"account.1","name":"One"}},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if _, err := Parse(strings.NewReader(tc.input)); err == nil {
				t.Fatalf("expected error for case %s, got nil", tc.name)
			}
		})
	}
}

func TestParseNilReader(t *testing.T) {
	if _, err := Parse(nil); err == nil {
		t.Fatal("expected error for nil reader")
	}
}

func TestParseBounds(t *testing.T) {
	valid := `[{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main","characters":[{"accountId":"account.1","name":"One"},{"accountId":"account.2","name":"Two"}]},{"_T":"LogPlayerMakeGroggy","_D":"2026-02-01T10:02:00Z","victim":{"accountId":"account.2","name":"Two"}},{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z"}]`

	t.Run("stream-bytes-limit", func(t *testing.T) {
		lim := limits{streamBytes: int64(len(valid) - 1), eventBytes: 1 << 20, arrayElements: 100, players: 100, combatEvents: 100}
		_, err := parseWithLimits(strings.NewReader(valid), lim)
		if !errors.Is(err, errStreamTooLarge) {
			t.Fatalf("expected errStreamTooLarge, got %v", err)
		}
	})

	t.Run("exact-stream-bytes-succeeds", func(t *testing.T) {
		lim := limits{streamBytes: int64(len(valid)), eventBytes: 1 << 20, arrayElements: 100, players: 100, combatEvents: 100}
		if _, err := parseWithLimits(strings.NewReader(valid), lim); err != nil {
			t.Fatalf("expected exact stream size to succeed, got %v", err)
		}
	})

	t.Run("event-bytes-limit", func(t *testing.T) {
		lim := limits{streamBytes: 1 << 20, eventBytes: 32, arrayElements: 100, players: 100, combatEvents: 100}
		_, err := parseWithLimits(strings.NewReader(valid), lim)
		if !errors.Is(err, errEventTooLarge) {
			t.Fatalf("expected errEventTooLarge, got %v", err)
		}
	})

	t.Run("array-element-limit", func(t *testing.T) {
		lim := limits{streamBytes: 1 << 20, eventBytes: 1 << 20, arrayElements: 2, players: 100, combatEvents: 100}
		if _, err := parseWithLimits(strings.NewReader(valid), lim); err == nil {
			t.Fatal("expected element count limit error")
		}
	})

	t.Run("player-limit", func(t *testing.T) {
		lim := limits{streamBytes: 1 << 20, eventBytes: 1 << 20, arrayElements: 100, players: 1, combatEvents: 100}
		if _, err := parseWithLimits(strings.NewReader(valid), lim); err == nil {
			t.Fatal("expected player count limit error")
		}
	})

	t.Run("combat-event-limit", func(t *testing.T) {
		lim := limits{streamBytes: 1 << 20, eventBytes: 1 << 20, arrayElements: 100, players: 100, combatEvents: 0}
		if _, err := parseWithLimits(strings.NewReader(valid), lim); err == nil {
			t.Fatal("expected combat event count limit error")
		}
	})
}
