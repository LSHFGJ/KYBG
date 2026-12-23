package pubgtelemetry

import (
	"bufio"
	"bytes"
	"encoding/json/jsontext"
	"errors"
	"fmt"
	"io"
	"slices"
	"time"
)

const replayReadBufferBytes = 256 << 10

// Replay preserves all observations, including warm-up and post-match records.
// Match matches Parse, including its roster order. Players indexes all accounts
// seen in the roster or observations, including warm-up participants. Tracks
// use the same account IDs. All timelines are in stable UTC order.
type Replay struct {
	Match   Match
	Teams   map[string]int
	Players map[string]Player
	Tracks  map[string][]Position
	Events  []ReplayEvent
	Zones   []ZoneSnapshot
}

// Location is PUBG's absolute east, south and height in centimetres.
type Location struct{ X, Y, Z float64 }

type PositionSource uint8

const (
	Periodic PositionSource = iota
	EventPosition
)

// Position is an observation, never an interpolation. Missing marks a break
// in periodic coverage (absent or all-zero location). ElapsedTime (seconds) and NumAlivePlayers come from
// LogPlayerPosition. At provides the full resolution clock for every source.
type Position struct {
	At              time.Time
	Location        Location
	Source          PositionSource
	Missing         bool
	ElapsedTime     float64
	NumAlivePlayers int
	Alive           bool
	DBNO            bool
	InVehicle       bool
	VehicleID       string
	VehicleType     string
}

const (
	Attack  Kind = "attack"
	Damage  Kind = "damage"
	Door    Kind = "door"
	Respawn Kind = "respawn"
)

// ReplayEvent supplements Match.Events. Attacker is the actor for door and
// respawn events. Environmental damage can have no attacker.
type ReplayEvent struct {
	At                               time.Time
	Kind                             Kind
	Attacker, Victim                 Player
	AttackerLocation, VictimLocation *Location
	AttackType                       string
	Damage                           float64
	DamageType                       string
	DoorStatus                       string
}

// Circle uses centimetres for both centre and radius.
type Circle struct {
	Center Location
	Radius float64
}

// ZoneSnapshot stores the current blue boundary (SafetyZone) and the next
// safe circle (PoisonGasWarning). An absent or inactive circle is nil.
// Phase comes from an explicit phase or the latest preceding LogPhaseChange.
// IsGame preserves the separate fractional common.isGame value when present.
type ZoneSnapshot struct {
	At               time.Time
	ElapsedTime      float64
	NumAlivePlayers  int
	SafetyZone       *Circle
	PoisonGasWarning *Circle
	Phase            *int
	IsGame           *float64
}

type replayBuilder struct {
	Replay
	samples int
	phases  []phaseChange
}

// ParseReplay streams an official telemetry array. Limits are 128 MiB total,
// 4 MiB per object, 1M records, 10k players, 500k observations, 100k combat
// events, 200k additional events (including phase changes) and 10k snapshots.
func ParseReplay(r io.Reader) (Replay, error) {
	return parseReplayWithLimits(r, defaultLimits)
}

func parseReplayWithLimits(r io.Reader, lim limits) (Replay, error) {
	if r == nil {
		return Replay{}, errors.New("telemetry reader must not be nil")
	}
	b := &replayBuilder{Replay: Replay{Teams: make(map[string]int), Players: make(map[string]Player), Tracks: make(map[string][]Position)}}
	p := parser{lim: lim, playerIndex: make(map[string]int), replay: b}
	if err := p.consumeReplay(r); err != nil {
		return Replay{}, err
	}
	m, err := p.finalize()
	if err != nil {
		return Replay{}, err
	}
	b.Match = m
	for _, track := range b.Tracks {
		slices.SortStableFunc(track, func(a, b Position) int { return a.At.Compare(b.At) })
	}
	slices.SortStableFunc(b.Events, func(a, b ReplayEvent) int { return a.At.Compare(b.At) })
	b.orderZones()
	return b.Replay, nil
}

// Limit before ReadValue so an unfinished object cannot consume the stream
// budget. PeekKind accounts for the comma and whitespace between objects.
func (p *parser) consumeReplay(r io.Reader) error {
	stream := &boundedReader{r: r, remaining: p.lim.streamBytes}
	buffered := bufio.NewReaderSize(stream, replayReadBufferBytes)
	input := &io.LimitedReader{R: buffered, N: int64(p.lim.eventBytes) + 1}
	dec := jsontext.NewDecoder(input)
	if err := delimiter(dec, dec.PeekKind(), '['); err != nil {
		return err
	}
	for count := 0; ; count++ {
		kind := dec.PeekKind()
		if kind != '{' {
			if err := delimiter(dec, kind, ']'); err != nil {
				return err
			}
			break
		}
		if count >= p.lim.arrayElements {
			return errors.New("telemetry stream exceeds event count limit")
		}
		raw, err := p.readObservation(dec, input)
		if err != nil {
			return fmt.Errorf("decode telemetry element %d: %w", count, err)
		}
		if err := p.handleRaw(raw); err != nil {
			return fmt.Errorf("telemetry element %d: %w", count, err)
		}
		input.N = int64(p.lim.eventBytes) + 1
	}
	input.N = p.lim.streamBytes + 1
	return replayEnd(dec)
}

func replayEnd(dec *jsontext.Decoder) error {
	if dec.PeekKind() == jsontext.KindInvalid {
		if _, err := dec.ReadToken(); err == io.EOF {
			return nil
		} else if err != nil {
			return err
		}
	}
	return errors.New("unexpected trailing data after telemetry array")
}

func delimiter(dec *jsontext.Decoder, kind, want jsontext.Kind) error {
	if kind != want && kind != jsontext.KindInvalid {
		return fmt.Errorf("expected telemetry array delimiter %c", want)
	}
	_, err := dec.ReadToken()
	return err
}

func (p *parser) readObservation(dec *jsontext.Decoder, input *io.LimitedReader) ([]byte, error) {
	buffered := bytes.TrimLeft(dec.UnreadBuffer(), ", \r\n\t")
	input.N = int64(p.lim.eventBytes-len(buffered)) + 1
	raw, err := dec.ReadValue()
	if len(raw) > p.lim.eventBytes || (err != nil && input.N <= 0) {
		return nil, errEventTooLarge
	}
	return raw, err
}

func (p *parser) indexReplayPlayer(player Player) error {
	if _, exists := p.replay.Players[player.ID]; exists {
		return nil
	}
	if len(p.replay.Players) >= p.lim.players {
		return errors.New("telemetry player count exceeds limit")
	}
	p.replay.Players[player.ID] = player
	return nil
}
