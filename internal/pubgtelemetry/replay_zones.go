package pubgtelemetry

import (
	"errors"
	"slices"
	"time"
)

type phaseChange struct {
	at    time.Time
	phase *int
}

type rawState struct {
	ElapsedTime                                  float64
	NumAlivePlayers                              int
	SafetyZonePosition, PoisonGasWarningPosition *rawLocation
	SafetyZoneRadius, PoisonGasWarningRadius     *float64
	Phase                                        *int
}

func circle(position *rawLocation, radius *float64) (*Circle, error) {
	if radius == nil && position == nil {
		return nil, nil
	}
	if radius == nil || *radius < 0 {
		return nil, errors.New("invalid zone radius")
	}
	if *radius == 0 {
		return nil, nil
	}
	loc, err := position.decode()
	if err != nil || loc == nil {
		return nil, errors.New("invalid zone center")
	}
	return &Circle{*loc, *radius}, nil
}

func (b *replayBuilder) collectZone(lim limits, name string, raw []byte) error {
	event, err := decodeEvent[struct {
		At        string `json:"_D"`
		GameState *rawState
		Common    struct{ IsGame *float64 }
		Phase     *int
	}](raw)
	if err != nil {
		return err
	}
	at, err := parseTimestamp(event.At)
	if err != nil {
		return err
	}
	if name == "LogPhaseChange" {
		if len(b.Events)+len(b.phases) >= lim.replayEvents {
			return errors.New("telemetry replay event count exceeds limit")
		}
		if event.Phase == nil {
			return errors.New("missing zone phase")
		}
		b.phases = append(b.phases, phaseChange{at, event.Phase})
		return nil
	}
	if len(b.Zones) >= lim.zoneSnapshots {
		return errors.New("telemetry zone snapshot count exceeds limit")
	}
	state := event.GameState
	if state == nil {
		return errors.New("missing game state")
	}
	if state.Phase == nil {
		state.Phase = event.Phase
	}
	return b.snapshot(at, state, event.Common.IsGame)
}

func (b *replayBuilder) snapshot(at time.Time, state *rawState, isGame *float64) error {
	safe, err := circle(state.SafetyZonePosition, state.SafetyZoneRadius)
	if err != nil {
		return err
	}
	next, err := circle(state.PoisonGasWarningPosition, state.PoisonGasWarningRadius)
	if err != nil {
		return err
	}
	b.Zones = append(b.Zones, ZoneSnapshot{
		At: at, ElapsedTime: state.ElapsedTime, NumAlivePlayers: state.NumAlivePlayers,
		SafetyZone: safe, PoisonGasWarning: next, Phase: state.Phase, IsGame: isGame,
	})
	return nil
}

func (b *replayBuilder) orderZones() {
	slices.SortStableFunc(b.Zones, func(a, b ZoneSnapshot) int { return a.At.Compare(b.At) })
	slices.SortStableFunc(b.phases, func(a, b phaseChange) int { return a.at.Compare(b.at) })
	var phase *int
	i := 0
	for j, z := range b.Zones {
		for i < len(b.phases) && !b.phases[i].at.After(z.At) {
			phase = b.phases[i].phase
			i++
		}
		if z.Phase == nil {
			b.Zones[j].Phase = phase
		}
	}
}
