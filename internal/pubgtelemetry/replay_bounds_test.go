package pubgtelemetry

import (
	"errors"
	"strings"
	"testing"
	"testing/iotest"
)

func TestReplayLimits(t *testing.T) {
	text := array(position, damage, zone)
	exact := limits{streamBytes: int64(len(text)), eventBytes: max(len(zone), len(damage), len(position)),
		arrayElements: 5, players: 2, positionSamples: 3, zoneSnapshots: 1, replayEvents: 1}
	if _, err := parseReplayWithLimits(strings.NewReader(text), exact); err != nil {
		t.Fatal(err)
	}
	for _, tc := range []struct {
		name    string
		lower   func(*limits)
		message string
	}{
		{"bytes", func(l *limits) { l.streamBytes-- }, "byte limit"},
		{"event", func(l *limits) { l.eventBytes-- }, "event exceeds"},
		{"elements", func(l *limits) { l.arrayElements-- }, "event count"},
		{"players", func(l *limits) { l.players-- }, "player count"},
		{"positions", func(l *limits) { l.positionSamples-- }, "position sample"},
		{"zones", func(l *limits) { l.zoneSnapshots-- }, "zone snapshot"},
		{"events", func(l *limits) { l.replayEvents-- }, "replay event"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			lim := exact
			tc.lower(&lim)
			got, err := parseReplayWithLimits(strings.NewReader(text), lim)
			if err == nil || !strings.Contains(err.Error(), tc.message) || got.Tracks != nil {
				t.Fatalf("%v: %+v", err, got)
			}
		})
	}
}

func TestReplayStopsReadingOversizeEvent(t *testing.T) {
	lim := defaultLimits
	lim.eventBytes = 1024
	r := strings.NewReader("[" + matchOpen + ", " + `{"_T":"Unknown","data":"` + strings.Repeat("a", 1<<20))
	_, err := parseReplayWithLimits(r, lim)
	if !errors.Is(err, errEventTooLarge) || r.Len() < 1<<19 {
		t.Fatalf("remaining %d: %v", r.Len(), err)
	}
}

func TestReplayRejectsInvalidInput(t *testing.T) {
	if _, err := ParseReplay(nil); err == nil {
		t.Fatal("accepted nil reader")
	}
	broken := errors.New("reader failed")
	if _, err := ParseReplay(iotest.ErrReader(broken)); !errors.Is(err, broken) {
		t.Fatal(err)
	}
	for _, input := range []string{
		"{}", "[]", "[" + matchOpen + "]", array(position) + "x", array("null"), array("1"), array("{}"),
		array(strings.Replace(position, "00:00:05", "bad", 1)),
		array(strings.Replace(position, `"x":125.5`, `"x":null`, 1)),
		array(strings.Replace(position, first, "null", 1)),
		array(strings.Replace(damage, second, "null", 1)),
		array(strings.Replace(zone, "12.5", "-1", 1)),
		array(strings.Replace(zone, "12.5", "1e400", 1)),
		array(`{"_T":"LogGameStatePeriodic","_D":"2026-01-01T00:00:10Z"}`),
	} {
		if _, err := ParseReplay(strings.NewReader(input)); err == nil {
			t.Errorf("accepted %s", input)
		}
	}
}

func TestLegacyParseIgnoresReplayFields(t *testing.T) {
	input := array(`{"_T":"LogPlayerPosition","character":"invalid"}`,
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:05Z","character":{"accountId":"a","name":"b","location":1}}`)
	if _, err := Parse(strings.NewReader(input)); err != nil {
		t.Fatal(err)
	}
}

func TestReplayPhaseAndCombatLimits(t *testing.T) {
	lim := defaultLimits
	lim.combatEvents = 0
	landing := `{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:03Z","character":` + first + `}`
	if _, err := parseReplayWithLimits(strings.NewReader(array(landing)), lim); err == nil {
		t.Fatal("accepted combat event")
	}
	lim.replayEvents = 1
	phase := `{"_T":"LogPhaseChange","_D":"2026-01-01T00:00:05Z","phase":2}`
	for _, input := range []string{array(phase, phase), array(phase, damage), array(damage, phase)} {
		if _, err := parseReplayWithLimits(strings.NewReader(input), lim); err == nil {
			t.Fatal("accepted excess phase or damage event")
		}
	}
}

func TestReplayStreamProbe(t *testing.T) {
	input := array(zone) + " \t"
	lim := defaultLimits
	lim.streamBytes = int64(len(input))
	if _, err := parseReplayWithLimits(iotest.OneByteReader(strings.NewReader(input)), lim); err != nil {
		t.Fatal(err)
	}
	if _, err := parseReplayWithLimits(iotest.OneByteReader(strings.NewReader(input+" ")), lim); !errors.Is(err, errStreamTooLarge) {
		t.Fatal(err)
	}
}
