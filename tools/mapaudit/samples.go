package main

import (
	"bytes"
	"cmp"
	"errors"
	"fmt"
	"io"
	"maps"
	"slices"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

const (
	kindPosition       = "position"
	kindInteraction    = "interaction"
	kindDoor           = "door"
	eventSwimStart     = "LogSwimStart"
	eventSwimEnd       = "LogSwimEnd"
	eventObjectDestroy = "LogObjectDestroy"
	doorObjectType     = "Door"
)

type sample struct {
	kind, player, actorType string
	at                      time.Duration
	point                   [3]float32
}

type observations struct {
	name     string
	periodic int
	samples  []sample
}

type lifeKind uint8

const (
	lifeKill lifeKind = iota
	lifeRespawn
	lifeLanding
	lifeSwimStart
	lifeSwimEnd
)

type lifeEvent struct {
	at   time.Time
	kind lifeKind
}

type playerState struct{ landed, dead, swimming bool }

func (s *playerState) apply(kind lifeKind) {
	switch kind {
	case lifeKill:
		*s = playerState{dead: true}
	case lifeRespawn:
		*s = playerState{}
	case lifeLanding:
		s.dead, s.landed = false, true
	case lifeSwimStart:
		s.swimming = true
	case lifeSwimEnd:
		s.swimming = false
	}
}

func (s playerState) eligible() bool {
	return s.landed && !s.dead && !s.swimming
}

// readSamples parses a telemetry stream and returns sorted, match-scoped,
// ground-filtered observations with anonymized in-memory player keys.
func readSamples(r io.Reader) (observations, error) {
	if r == nil {
		return observations{}, errors.New("telemetry reader must not be nil")
	}
	var raw bytes.Buffer
	replay, err := pubgtelemetry.ParseReplay(io.TeeReader(r, &raw))
	if err != nil {
		return observations{}, err
	}
	extra, err := parseExtraEvents(&raw, replay.Match)
	if err != nil {
		return observations{}, err
	}
	aliases := make(map[string]string, len(replay.Players))
	for i, id := range slices.Sorted(maps.Keys(replay.Players)) {
		aliases[id] = fmt.Sprintf("#%d", i+1)
	}
	b := sampleBuilder{replay: replay, aliases: aliases, types: extra.types, timelines: buildTimelines(replay, extra.swims), samples: extra.doorSamples(aliases)}
	for _, id := range slices.Sorted(maps.Keys(replay.Tracks)) {
		b.addPlayerPositions(id)
	}
	b.addInteractions()
	slices.SortStableFunc(b.samples, func(a, b sample) int { return cmp.Compare(a.at, b.at) })
	return observations{name: replay.Match.Map, periodic: b.periodic, samples: b.samples}, nil
}

func buildTimelines(replay pubgtelemetry.Replay, swims map[string][]lifeEvent) map[string][]lifeEvent {
	out := make(map[string][]lifeEvent, len(replay.Tracks))
	for _, ev := range replay.Match.Events {
		if ev.At.Before(replay.Match.Start) {
			continue
		}
		switch ev.Kind {
		case pubgtelemetry.Landing:
			out[ev.Attacker.ID] = append(out[ev.Attacker.ID], lifeEvent{at: ev.At, kind: lifeLanding})
		case pubgtelemetry.Kill:
			out[ev.Victim.ID] = append(out[ev.Victim.ID], lifeEvent{at: ev.At, kind: lifeKill})
		}
	}
	for _, ev := range replay.Events {
		if ev.Kind == pubgtelemetry.Respawn && !ev.At.Before(replay.Match.Start) {
			out[ev.Attacker.ID] = append(out[ev.Attacker.ID], lifeEvent{at: ev.At, kind: lifeRespawn})
		}
	}
	for id, list := range swims {
		out[id] = append(out[id], list...)
	}
	for id, list := range out {
		slices.SortStableFunc(list, func(a, b lifeEvent) int { return cmp.Or(a.at.Compare(b.at), cmp.Compare(a.kind, b.kind)) })
		out[id] = list
	}
	return out
}

type sampleBuilder struct {
	replay         pubgtelemetry.Replay
	aliases, types map[string]string
	timelines      map[string][]lifeEvent
	samples        []sample
	periodic       int
}

func (b *sampleBuilder) addPlayerPositions(id string) {
	match, events := b.replay.Match, b.timelines[id]
	var state playerState
	for _, pos := range b.replay.Tracks[id] {
		if pos.Source == pubgtelemetry.Periodic {
			b.periodic++
		}
		for len(events) > 0 && !events[0].at.After(pos.At) {
			state.apply(events[0].kind)
			events = events[1:]
		}
		if !isGroundPeriodic(pos, match) || !state.eligible() {
			continue
		}
		if world, ok := toWorldPoint(pos.Location); ok {
			b.samples = append(b.samples, sample{kind: kindPosition, player: b.aliases[id], actorType: b.types[id], at: pos.At.Sub(match.Start), point: world})
		}
	}
}

func isGroundPeriodic(pos pubgtelemetry.Position, match pubgtelemetry.Match) bool {
	if !inMatchWindow(pos.At, match) || pos.Source != pubgtelemetry.Periodic {
		return false
	}
	return !pos.Missing && pos.Alive && !pos.DBNO && !pos.InVehicle
}

func (b *sampleBuilder) addInteractions() {
	match := b.replay.Match
	for _, ev := range b.replay.Events {
		if ev.Kind != pubgtelemetry.Door || !inMatchWindow(ev.At, match) || ev.AttackerLocation == nil {
			continue
		}
		if world, ok := toWorldPoint(*ev.AttackerLocation); ok {
			b.samples = append(b.samples, sample{kind: kindInteraction, player: b.aliases[ev.Attacker.ID], actorType: b.types[ev.Attacker.ID], at: ev.At.Sub(match.Start), point: world})
		}
	}
}

func inMatchWindow(at time.Time, match pubgtelemetry.Match) bool {
	return !at.Before(match.Start) && !at.After(match.End)
}

func toWorldPoint(loc pubgtelemetry.Location) ([3]float32, bool) {
	if loc == (pubgtelemetry.Location{}) {
		return [3]float32{}, false
	}
	if world, ok := map3d.ToWorld(loc); ok && world != ([3]float32{}) {
		return world, true
	}
	return [3]float32{}, false
}
