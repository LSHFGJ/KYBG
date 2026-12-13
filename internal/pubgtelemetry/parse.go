package pubgtelemetry

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"slices"
	"strings"
	"time"
)

type limits struct {
	streamBytes     int64
	eventBytes      int
	arrayElements   int
	players         int
	combatEvents    int
	positionSamples int
	zoneSnapshots   int
	replayEvents    int
}

var defaultLimits = limits{
	streamBytes:     128 << 20,
	eventBytes:      4 << 20,
	arrayElements:   1_000_000,
	players:         10_000,
	combatEvents:    100_000,
	positionSamples: 500_000,
	zoneSnapshots:   10_000,
	replayEvents:    200_000,
}

var (
	errStreamTooLarge = errors.New("telemetry stream exceeds byte limit")
	errEventTooLarge  = errors.New("telemetry event exceeds byte limit")
)

type boundedReader struct {
	r         io.Reader
	remaining int64
}

func (b *boundedReader) Read(p []byte) (int, error) {
	if b.remaining <= 0 {
		var probe [1]byte
		n, err := b.r.Read(probe[:])
		if n > 0 {
			return 0, errStreamTooLarge
		}
		if err != nil {
			return 0, err
		}
		return 0, io.EOF
	}
	if int64(len(p)) > b.remaining {
		p = p[:b.remaining]
	}
	n, err := b.r.Read(p)
	b.remaining -= int64(n)
	return n, err
}

// Parse decodes an official PUBG Steam telemetry JSON array from r into a Match.
func Parse(r io.Reader) (Match, error) {
	return parseWithLimits(r, defaultLimits)
}

func parseWithLimits(r io.Reader, lim limits) (Match, error) {
	if r == nil {
		return Match{}, errors.New("telemetry reader must not be nil")
	}
	dec := json.NewDecoder(&boundedReader{r: r, remaining: lim.streamBytes})
	if err := expectArrayStart(dec); err != nil {
		return Match{}, err
	}
	p := &parser{
		lim:         lim,
		playerIndex: make(map[string]int),
	}
	if err := p.consumeEvents(dec); err != nil {
		return Match{}, err
	}
	if err := expectArrayEnd(dec); err != nil {
		return Match{}, err
	}
	return p.finalize()
}

func expectArrayStart(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return fmt.Errorf("read telemetry array start: %w", err)
	}
	if delim, ok := tok.(json.Delim); !ok || delim != '[' {
		return errors.New("telemetry root must be a JSON array")
	}
	return nil
}

func expectArrayEnd(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return fmt.Errorf("read telemetry array end: %w", err)
	}
	if delim, ok := tok.(json.Delim); !ok || delim != ']' {
		return errors.New("expected closing telemetry array delimiter")
	}
	if _, err := dec.Token(); err != io.EOF {
		if err == nil {
			return errors.New("unexpected trailing data after telemetry array")
		}
		return fmt.Errorf("read trailing telemetry data: %w", err)
	}
	return nil
}

type parser struct {
	replay      *replayBuilder
	lim         limits
	sawDef      bool
	matchID     string
	sawStart    bool
	mapName     string
	start       time.Time
	sawEnd      bool
	end         time.Time
	playerIndex map[string]int
	players     []Player
	events      []Event
}

func (p *parser) consumeEvents(dec *json.Decoder) error {
	for count := 0; dec.More(); count++ {
		if count >= p.lim.arrayElements {
			return errors.New("telemetry stream exceeds event count limit")
		}
		var raw json.RawMessage
		if err := dec.Decode(&raw); err != nil {
			return fmt.Errorf("decode telemetry element %d: %w", count, err)
		}
		if len(raw) > p.lim.eventBytes {
			return errEventTooLarge
		}
		if err := p.handleRaw(raw); err != nil {
			return fmt.Errorf("telemetry element %d: %w", count, err)
		}
	}
	return nil
}

func (p *parser) handleRaw(raw []byte) error {
	trimmed := bytes.TrimSpace(raw)
	if len(trimmed) == 0 || trimmed[0] != '{' {
		return errors.New("telemetry element must be a JSON object")
	}
	var env rawEnvelope
	if err := json.Unmarshal(trimmed, &env); err != nil {
		return fmt.Errorf("decode telemetry envelope: %w", err)
	}
	if strings.TrimSpace(env.Type) == "" {
		return errors.New("telemetry event missing _T type")
	}
	if err := p.dispatch(env.Type, trimmed); err != nil {
		return err
	}
	if p.replay != nil {
		return p.replay.collect(p, env.Type, trimmed)
	}
	return nil
}

func (p *parser) addRoster(entries []rawCharacterEntry) error {
	for _, entry := range entries {
		player, err := extractCharacterEntry(entry)
		if err != nil {
			return err
		}
		if err := p.addPlayer(player); err != nil {
			return err
		}
	}
	return nil
}

func (p *parser) recordEvent(ev Event) error {
	if len(p.events) >= p.lim.combatEvents {
		return errors.New("telemetry combat event count exceeds limit")
	}
	for _, player := range []Player{ev.Attacker, ev.Victim, ev.Knocker, ev.Finisher} {
		if err := p.addPlayer(player); err != nil {
			return err
		}
	}
	p.events = append(p.events, ev)
	return nil
}

func (p *parser) addPlayer(player Player) error {
	if player == (Player{}) {
		return nil
	}
	if _, exists := p.playerIndex[player.ID]; exists {
		return nil
	}
	if len(p.players) >= p.lim.players {
		return errors.New("telemetry player count exceeds limit")
	}
	if p.replay != nil {
		if err := p.indexReplayPlayer(player); err != nil {
			return err
		}
	}
	p.playerIndex[player.ID] = len(p.players)
	p.players = append(p.players, player)
	return nil
}

func (p *parser) finalize() (Match, error) {
	if !p.sawStart {
		return Match{}, errors.New("missing mandatory LogMatchStart event")
	}
	if !p.sawEnd {
		return Match{}, errors.New("missing mandatory LogMatchEnd event")
	}
	if p.end.Before(p.start) {
		return Match{}, errors.New("conflicting landmarks: LogMatchEnd precedes LogMatchStart")
	}
	slices.SortStableFunc(p.events, func(a, b Event) int {
		return a.At.Compare(b.At)
	})
	return Match{
		ID:      p.matchID,
		Map:     p.mapName,
		Start:   p.start,
		End:     p.end,
		Players: p.players,
		Events:  p.events,
	}, nil
}
