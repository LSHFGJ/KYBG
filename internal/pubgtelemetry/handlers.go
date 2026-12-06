package pubgtelemetry

import (
	"errors"
	"fmt"
	"strings"
)

func (p *parser) dispatch(kind string, raw []byte) error {
	switch kind {
	case eventMatchDefinition:
		return p.handleMatchDefinition(raw)
	case eventMatchStart:
		return p.handleMatchStart(raw)
	case eventMatchEnd:
		return p.handleMatchEnd(raw)
	case eventParachuteLanding:
		return p.handleParachuteLanding(raw)
	case eventMakeGroggy:
		return p.handleGroggy(raw)
	case eventPlayerKill:
		return p.handleKill(raw)
	case eventPlayerKillV2:
		return p.handleKillV2(raw)
	default:
		return nil
	}
}

func (p *parser) handleMatchDefinition(raw []byte) error {
	ev, err := decodeEvent[rawMatchDefinition](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", eventMatchDefinition, err)
	}
	if _, err := parseTimestamp(ev.At); err != nil {
		return err
	}
	matchID, err := decodeOptionalString(ev.MatchID, "LogMatchDefinition.MatchId")
	if err != nil {
		return err
	}
	if p.sawDef && matchID != p.matchID {
		return errors.New("conflicting LogMatchDefinition MatchId")
	}
	p.sawDef = true
	p.matchID = matchID
	return nil
}

func (p *parser) handleMatchStart(raw []byte) error {
	ev, err := decodeEvent[rawMatchStart](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", eventMatchStart, err)
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	if strings.TrimSpace(ev.MapName) == "" {
		return errors.New("LogMatchStart missing mapName")
	}
	if p.sawStart && (!p.start.Equal(at) || p.mapName != ev.MapName) {
		return errors.New("conflicting LogMatchStart landmark")
	}
	p.sawStart = true
	p.start = at
	p.mapName = ev.MapName
	return p.addRoster(ev.Characters)
}

func (p *parser) handleMatchEnd(raw []byte) error {
	ev, err := decodeEvent[rawMatchEnd](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", eventMatchEnd, err)
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	if p.sawEnd && !p.end.Equal(at) {
		return errors.New("conflicting LogMatchEnd landmark")
	}
	p.sawEnd = true
	p.end = at
	return p.addRoster(ev.Characters)
}

func (p *parser) handleParachuteLanding(raw []byte) error {
	ev, err := decodeEvent[rawParachuteLanding](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", eventParachuteLanding, err)
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	actor, err := requiredPlayer(ev.Character, "character")
	if err != nil {
		return err
	}
	return p.recordEvent(Event{At: at, Kind: Landing, Attacker: actor})
}

func (p *parser) handleGroggy(raw []byte) error {
	ev, err := decodeEvent[rawMakeGroggy](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", eventMakeGroggy, err)
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	attacker, err := optionalPlayer(ev.Attacker, "attacker")
	if err != nil {
		return err
	}
	victim, err := requiredPlayer(ev.Victim, "victim")
	if err != nil {
		return err
	}
	return p.recordEvent(Event{At: at, Kind: Knock, Attacker: attacker, Victim: victim})
}

func (p *parser) handleKill(raw []byte) error {
	ev, err := decodeEvent[rawPlayerKill](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", eventPlayerKill, err)
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	killer, err := optionalPlayer(ev.Killer, "killer")
	if err != nil {
		return err
	}
	victim, err := requiredPlayer(ev.Victim, "victim")
	if err != nil {
		return err
	}
	assistant, err := optionalPlayer(ev.Assistant, "assistant")
	if err != nil {
		return err
	}
	if err := p.addPlayer(assistant); err != nil {
		return err
	}
	return p.recordEvent(Event{At: at, Kind: Kill, Attacker: killer, Victim: victim})
}

func (p *parser) handleKillV2(raw []byte) error {
	ev, err := decodeEvent[rawPlayerKillV2](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", eventPlayerKillV2, err)
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	victim, err := requiredPlayer(ev.Victim, "victim")
	if err != nil {
		return err
	}
	killer, err := optionalPlayer(ev.Killer, "killer")
	if err != nil {
		return err
	}
	knocker, err := optionalPlayer(ev.DBNOMaker, "dBNOMaker")
	if err != nil {
		return err
	}
	finisher, err := optionalPlayer(ev.Finisher, "finisher")
	if err != nil {
		return err
	}
	return p.recordEvent(Event{
		At:       at,
		Kind:     Kill,
		Attacker: killer,
		Victim:   victim,
		Knocker:  knocker,
		Finisher: finisher,
	})
}
