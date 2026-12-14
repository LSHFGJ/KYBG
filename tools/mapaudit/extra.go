package main

import (
	"encoding/json"
	"encoding/json/jsontext"
	"errors"
	"fmt"
	"io"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

type extraEvents struct {
	types map[string]string
	match pubgtelemetry.Match
	swims map[string][]lifeEvent
	doors []observedDoor
}

type observedDoor struct {
	actor string
	at    time.Duration
	point [3]float32
}

func (c *extraEvents) doorSamples(aliases map[string]string) []sample {
	out := make([]sample, 0, len(c.doors))
	for _, door := range c.doors {
		id := door.actor
		if id != "" && aliases[id] == "" {
			aliases[id] = fmt.Sprintf("#%d", len(aliases)+1)
		}
		out = append(out, sample{kind: kindDoor, player: aliases[id], actorType: c.types[id], at: door.at, point: door.point})
	}
	return out
}

type rawExtraEvent struct {
	Type           string `json:"_T"`
	At             string `json:"_D"`
	ObjectType     string `json:"objectType"`
	ObjectLocation *struct{ X, Y, Z *float64 }
	Character      *struct {
		AccountID string `json:"accountId"`
		Type      string `json:"type"`
	}
}

func parseExtraEvents(r io.Reader, match pubgtelemetry.Match) (extraEvents, error) {
	dec := jsontext.NewDecoder(r)
	tok, err := dec.ReadToken()
	if err != nil || tok.Kind() != '[' {
		return extraEvents{}, errors.New("expected telemetry JSON array")
	}
	out := extraEvents{match: match, types: make(map[string]string), swims: make(map[string][]lifeEvent)}
	for dec.PeekKind() == '{' {
		val, err := dec.ReadValue()
		if err != nil {
			return extraEvents{}, err
		}
		if err := out.handle(val); err != nil {
			return extraEvents{}, err
		}
	}
	return out, nil
}

func (c *extraEvents) handle(raw []byte) error {
	var env struct {
		Type string `json:"_T"`
	}
	if err := json.Unmarshal(raw, &env); err != nil {
		return err
	}
	switch env.Type {
	case eventSwimStart, eventSwimEnd, eventObjectDestroy, "LogPlayerPosition", "LogObjectInteraction":
	default:
		return nil
	}
	var ev rawExtraEvent
	if err := json.Unmarshal(raw, &ev); err != nil {
		return fmt.Errorf("decode %s: %w", env.Type, err)
	}
	if ev.Type == "LogPlayerPosition" || ev.Type == "LogObjectInteraction" {
		c.recordType(ev)
		return nil
	}
	if ev.Type == eventObjectDestroy && ev.ObjectType != doorObjectType {
		return nil
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	if ev.Type == eventObjectDestroy {
		return c.addDoor(at, ev)
	}
	return c.addSwim(at, ev)
}

func (c *extraEvents) addSwim(at time.Time, ev rawExtraEvent) error {
	if ev.Character == nil || strings.TrimSpace(ev.Character.AccountID) == "" {
		return errors.New("malformed swim character")
	}
	// Ignore warm-up swimming before match start (e.g. spawn island).
	if at.Before(c.match.Start) {
		return nil
	}
	kind := lifeSwimStart
	if ev.Type == eventSwimEnd {
		kind = lifeSwimEnd
	}
	c.swims[ev.Character.AccountID] = append(c.swims[ev.Character.AccountID], lifeEvent{at: at, kind: kind})
	return nil
}

func (c *extraEvents) addDoor(at time.Time, ev rawExtraEvent) error {
	if ev.ObjectLocation == nil {
		return nil
	}
	if ev.ObjectLocation.X == nil || ev.ObjectLocation.Y == nil || ev.ObjectLocation.Z == nil {
		return errors.New("incomplete telemetry location")
	}
	if !inMatchWindow(at, c.match) {
		return nil
	}
	loc := pubgtelemetry.Location{X: *ev.ObjectLocation.X, Y: *ev.ObjectLocation.Y, Z: *ev.ObjectLocation.Z}
	if world, ok := toWorldPoint(loc); ok {
		door := observedDoor{at: at.Sub(c.match.Start), point: world}
		if ev.Character != nil && strings.TrimSpace(ev.Character.AccountID) != "" {
			door.actor = ev.Character.AccountID
			c.recordType(ev)
		}
		c.doors = append(c.doors, door)
	}
	return nil
}

func parseTimestamp(raw string) (time.Time, error) {
	if raw == "" || strings.TrimSpace(raw) != raw {
		return time.Time{}, errors.New("telemetry timestamp must be non-empty RFC3339Nano")
	}
	parsed, err := time.Parse(time.RFC3339Nano, raw)
	if err != nil {
		return time.Time{}, fmt.Errorf("invalid telemetry timestamp: %w", err)
	}
	return parsed.UTC(), nil
}

// Only publish recognized, consistent telemetry types. Never echo arbitrary labels.
func (c *extraEvents) recordType(ev rawExtraEvent) {
	ch := ev.Character
	if ch == nil || ch.AccountID == "" || (ch.Type != "user_ai" && ch.Type != "user") {
		return
	}
	if old, ok := c.types[ch.AccountID]; ok && old != ch.Type {
		c.types[ch.AccountID] = ""
		return
	}
	c.types[ch.AccountID] = ch.Type
}
