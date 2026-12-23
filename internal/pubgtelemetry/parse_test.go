package pubgtelemetry

import (
	"slices"
	"strings"
	"testing"
	"testing/iotest"
	"time"
)

func mustTime(t *testing.T, raw string) time.Time {
	t.Helper()
	parsed, err := time.Parse(time.RFC3339Nano, raw)
	if err != nil {
		t.Fatalf("parse time %q: %v", raw, err)
	}
	return parsed.UTC()
}

func TestParseStandardKillV2AndBots(t *testing.T) {
	const input = `[
		{"_T":"LogMatchDefinition","_D":"2026-02-01T10:00:00.123Z","MatchId":"match.bro.official.pc-2018-30.steam.squad.fpp.2026.02.01.10.00000000-0000-0000-0000-000000000001"},
		{"_T":"LogPlayerPosition","_D":"2026-02-01T10:00:30Z","character":{"accountId":"account.alpha","name":"Alpha"}},
		{"_T":"LogFutureCustomEvent","note":"no timestamp on unknown event"},
		{"_T":"LogMatchStart","_D":"2026-02-01T10:01:00.500+02:00","mapName":"Baltic_Main","characters":[
			{"character":{"accountId":"account.alpha","name":"Alpha"},"primaryWeaponFirst":""},
			{"character":{"accountId":"ai.317","name":"Bot_317"},"primaryWeaponFirst":""}
		]},
		{"_T":"LogParachuteLanding","_D":"2026-02-01T10:02:00Z",
			"character":{"accountId":"account.alpha","name":"Alpha"},
			"distance":1234.5
		},
		{"_T":"LogPlayerMakeGroggy","_D":"2026-02-01T10:05:10.1234567Z",
			"attacker":{"accountId":"account.alpha","name":"Alpha"},
			"victim":{"accountId":"ai.317","name":"Bot_317"}
		},
		{"_T":"LogPlayerKillV2","_D":"2026-02-01T10:05:15.0000009Z",
			"dBNOMaker":{"accountId":"account.alpha","name":"Alpha"},
			"finisher":{"accountId":"account.bravo","name":"Bravo"},
			"killer":{"accountId":"account.alpha","name":"Alpha"},
			"victim":{"accountId":"ai.317","name":"Bot_317"}
		},
		{"_T":"LogMatchEnd","_D":"2026-02-01T10:25:00Z","characters":[
			{"character":{"accountId":"account.alpha","name":"Alpha"}},
			{"character":{"accountId":"account.bravo","name":"Bravo"}}
		]}
	]`

	got, err := Parse(iotest.OneByteReader(strings.NewReader(input)))
	if err != nil {
		t.Fatalf("Parse failed: %v", err)
	}
	assertStandardMatch(t, got)
}

func assertStandardMatch(t *testing.T, got Match) {
	t.Helper()
	wantID := "match.bro.official.pc-2018-30.steam.squad.fpp.2026.02.01.10.00000000-0000-0000-0000-000000000001"
	if got.ID != wantID || got.Map != "Baltic_Main" {
		t.Fatalf("unexpected match identity: %+v", got)
	}
	if !got.Start.Equal(mustTime(t, "2026-02-01T08:01:00.500Z")) || !got.End.Equal(mustTime(t, "2026-02-01T10:25:00Z")) {
		t.Fatalf("unexpected landmarks: start=%v end=%v", got.Start, got.End)
	}
	wantPlayers := []Player{
		{ID: "account.alpha", Name: "Alpha"},
		{ID: "ai.317", Name: "Bot_317"},
		{ID: "account.bravo", Name: "Bravo"},
	}
	if !slices.Equal(got.Players, wantPlayers) {
		t.Fatalf("players mismatch: got=%+v want=%+v", got.Players, wantPlayers)
	}
	wantEvents := []Event{
		{
			At:       mustTime(t, "2026-02-01T10:02:00Z"),
			Kind:     Landing,
			Attacker: Player{ID: "account.alpha", Name: "Alpha"},
		},
		{
			At:       mustTime(t, "2026-02-01T10:05:10.1234567Z"),
			Kind:     Knock,
			Attacker: Player{ID: "account.alpha", Name: "Alpha"},
			Victim:   Player{ID: "ai.317", Name: "Bot_317"},
		},
		{
			At:       mustTime(t, "2026-02-01T10:05:15.0000009Z"),
			Kind:     Kill,
			Attacker: Player{ID: "account.alpha", Name: "Alpha"},
			Victim:   Player{ID: "ai.317", Name: "Bot_317"},
			Knocker:  Player{ID: "account.alpha", Name: "Alpha"},
			Finisher: Player{ID: "account.bravo", Name: "Bravo"},
		},
	}
	if !slices.Equal(got.Events, wantEvents) {
		t.Fatalf("events mismatch: got=%+v want=%+v", got.Events, wantEvents)
	}
}

func TestParseLegacySchemaAndOptionalRoles(t *testing.T) {
	const input = `[
		{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Erangel_Main","characters":[
			{"accountId":"account.one","name":"One"}
		]},
		{"_T":"LogPlayerKillV2","_D":"2026-02-01T10:04:00Z",
			"dBNOMaker":null,
			"finisher":{"accountId":"","name":""},
			"killer":null,
			"victim":{"accountId":"account.two","name":"Two"}
		},
		{"_T":"LogPlayerMakeGroggy","_D":"2026-02-01T10:02:00Z",
			"attacker":{"accountId":"","name":""},
			"victim":{"accountId":"account.one","name":"One"}
		},
		{"_T":"LogPlayerKill","_D":"2026-02-01T10:03:00Z",
			"killer":{"accountId":"ai.9","name":"Bot_9"},
			"victim":{"accountId":"account.three","name":"Three"},
			"assistant":null
		},
		{"_T":"LogMatchEnd","_D":"2026-02-01T10:10:00Z","characters":[
			{"accountId":"ai.9","name":"Bot_9"}
		]}
	]`

	got, err := Parse(strings.NewReader(input))
	if err != nil {
		t.Fatalf("Parse failed: %v", err)
	}
	assertLegacyMatch(t, got)
}

func assertLegacyMatch(t *testing.T, got Match) {
	t.Helper()
	if got.ID != "" {
		t.Fatalf("expected empty ID when LogMatchDefinition is absent, got %q", got.ID)
	}
	wantPlayers := []Player{
		{ID: "account.one", Name: "One"},
		{ID: "account.two", Name: "Two"},
		{ID: "ai.9", Name: "Bot_9"},
		{ID: "account.three", Name: "Three"},
	}
	if !slices.Equal(got.Players, wantPlayers) {
		t.Fatalf("players mismatch: got=%+v want=%+v", got.Players, wantPlayers)
	}
	wantEvents := []Event{
		{
			At:     mustTime(t, "2026-02-01T10:02:00Z"),
			Kind:   Knock,
			Victim: Player{ID: "account.one", Name: "One"},
		},
		{
			At:       mustTime(t, "2026-02-01T10:03:00Z"),
			Kind:     Kill,
			Attacker: Player{ID: "ai.9", Name: "Bot_9"},
			Victim:   Player{ID: "account.three", Name: "Three"},
		},
		{
			At:     mustTime(t, "2026-02-01T10:04:00Z"),
			Kind:   Kill,
			Victim: Player{ID: "account.two", Name: "Two"},
		},
	}
	if !slices.Equal(got.Events, wantEvents) {
		t.Fatalf("events mismatch: got=%+v want=%+v", got.Events, wantEvents)
	}
}

func TestParseAbsentMatchIDAndConsistentDuplicates(t *testing.T) {
	const input = `[
		{"_T":"LogMatchDefinition","_D":"2026-02-01T09:59:00Z"},
		{"_T":"LogMatchDefinition","_D":"2026-02-01T09:59:01Z","MatchId":""},
		{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Desert_Main"},
		{"_T":"LogMatchStart","_D":"2026-02-01T12:00:00+02:00","mapName":"Desert_Main"},
		{"_T":"LogMatchEnd","_D":"2026-02-01T10:00:00Z"},
		{"_T":"LogMatchEnd","_D":"2026-02-01T10:00:00.000Z"}
	]`

	got, err := Parse(strings.NewReader(input))
	if err != nil {
		t.Fatalf("Parse failed: %v", err)
	}
	if got.ID != "" || got.Map != "Desert_Main" || !got.Start.Equal(got.End) {
		t.Fatalf("unexpected match result: %+v", got)
	}
	if len(got.Players) != 0 || len(got.Events) != 0 {
		t.Fatalf("expected empty players and events, got players=%v events=%v", got.Players, got.Events)
	}
}

func TestParseLandingOnlyAndSeparateKillRoles(t *testing.T) {
	const input = `[
		{"_T":"LogMatchStart","_D":"2026-02-01T10:00:00Z","mapName":"Tiger_Main"},
		{"_T":"LogParachuteLanding","_D":"2026-02-01T10:01:30Z",
			"character":{"accountId":"account.pacifist","name":"Pacifist"}
		},
		{"_T":"LogPlayerKillV2","_D":"2026-02-01T10:05:00Z",
			"dBNOMaker":{"accountId":"account.knocker","name":"Knocker"},
			"finisher":{"accountId":"account.finisher","name":"Finisher"},
			"killer":null,
			"victim":{"accountId":"ai.12","name":"Bot_12"}
		},
		{"_T":"LogMatchEnd","_D":"2026-02-01T10:15:00Z"}
	]`

	got, err := Parse(strings.NewReader(input))
	if err != nil {
		t.Fatalf("Parse failed: %v", err)
	}
	wantEvents := []Event{
		{
			At:       mustTime(t, "2026-02-01T10:01:30Z"),
			Kind:     Landing,
			Attacker: Player{ID: "account.pacifist", Name: "Pacifist"},
		},
		{
			At:       mustTime(t, "2026-02-01T10:05:00Z"),
			Kind:     Kill,
			Attacker: Player{},
			Victim:   Player{ID: "ai.12", Name: "Bot_12"},
			Knocker:  Player{ID: "account.knocker", Name: "Knocker"},
			Finisher: Player{ID: "account.finisher", Name: "Finisher"},
		},
	}
	if !slices.Equal(got.Events, wantEvents) {
		t.Fatalf("events mismatch: got=%+v want=%+v", got.Events, wantEvents)
	}
}

func TestExtractEventTypeFastPath(t *testing.T) {
	valid := []struct {
		raw  string
		want string
	}{
		{`{"_T":"LogMatchStart","a":[1,2,{"nested":"ok"}]}`, "LogMatchStart"},
		{`{"_T":null,"_t":"LogMatchEnd"}`, "LogMatchEnd"},
		{`{"extra":true,"_T":"UnknownCustom","tail":123}`, "UnknownCustom"},
	}
	for _, tc := range valid {
		got, err := extractEventType([]byte(tc.raw))
		if err != nil || got != tc.want {
			t.Fatalf("extractEventType(%s) = (%q, %v), want (%q, nil)", tc.raw, got, err, tc.want)
		}
	}
	invalid := []string{
		`{}`,
		`{"_T":""}`,
		`{"_T":"   "}`,
		`{"_T":null}`,
		`{"_T":42}`,
		`{"_T":true}`,
		`{"_T":"LogMatchStart","bad":}`,
		`{"_T":"LogMatchStart"}{}`,
	}
	for _, raw := range invalid {
		if got, err := extractEventType([]byte(raw)); err == nil {
			t.Fatalf("extractEventType(%s) = %q, expected error", raw, got)
		}
	}
}
