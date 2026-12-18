package pubgtelemetry

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"strings"
	"time"
)

type tacticsBuilder struct {
	TacticsReplay
	lim            limits
	startTeams     map[int]int
	sawStart       bool
	matchStartTime time.Time
	currentPhase   *int
}

// ParseTactics streams a PUBG telemetry JSON array into a TacticsReplay with
// inventory state, health sliding windows, and match hygiene audit.
func ParseTactics(r io.Reader) (TacticsReplay, error) {
	return parseTacticsWithLimits(r, defaultLimits)
}

func parseTacticsWithLimits(r io.Reader, lim limits) (TacticsReplay, error) {
	if r == nil {
		return TacticsReplay{}, errors.New("telemetry reader must not be nil")
	}
	dec := json.NewDecoder(&boundedReader{r: r, remaining: lim.streamBytes})
	if err := expectArrayStart(dec); err != nil {
		return TacticsReplay{}, err
	}
	b := &tacticsBuilder{
		TacticsReplay: TacticsReplay{Players: make(map[string]*TacticsPlayerState)},
		lim:           lim,
		startTeams:    make(map[int]int),
	}
	if err := consumeTactics(dec, b); err != nil {
		return TacticsReplay{}, err
	}
	if err := expectArrayEnd(dec); err != nil {
		return TacticsReplay{}, err
	}
	if !b.sawStart {
		return TacticsReplay{}, errors.New("telemetry stream missing LogMatchStart")
	}
	b.Hygiene = BuildHygieneReport(b.Players, b.startTeams)
	return b.TacticsReplay, nil
}

func consumeTactics(dec *json.Decoder, b *tacticsBuilder) error {
	for count := 0; dec.More(); count++ {
		if count >= b.lim.arrayElements {
			return errors.New("telemetry stream exceeds event count limit")
		}
		var raw json.RawMessage
		if err := dec.Decode(&raw); err != nil {
			return fmt.Errorf("decode telemetry element %d: %w", count, err)
		}
		if len(raw) > b.lim.eventBytes {
			return errEventTooLarge
		}
		if err := handleTacticsRaw(b, raw); err != nil {
			return fmt.Errorf("telemetry element %d: %w", count, err)
		}
	}
	return nil
}

func handleTacticsRaw(b *tacticsBuilder, raw []byte) error {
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
	return dispatchTactics(b, env.Type, trimmed)
}

func dispatchTactics(b *tacticsBuilder, kind string, raw []byte) error {
	ev, err := decodeEvent[rawTacticsEvent](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", kind, err)
	}
	at, err := parseTimestamp(ev.At)
	if err != nil {
		return err
	}
	ctx := tacticsCtx{kind: kind, at: at, elapsed: b.resolveElapsed(at, ev.ElapsedTime)}
	if handled, err := b.dispatchCore(ctx, &ev); handled || err != nil {
		return err
	}
	if handled, err := b.dispatchItemsAndHealth(ctx, &ev); handled || err != nil {
		return err
	}
	return b.dispatchCombatAndWorld(ctx, &ev)
}

func (b *tacticsBuilder) resolveElapsed(at time.Time, explicit float64) float64 {
	if explicit > 0 {
		return explicit
	}
	if b.sawStart {
		return max(0, at.Sub(b.matchStartTime).Seconds())
	}
	return 0
}

func (b *tacticsBuilder) dispatchCore(ctx tacticsCtx, ev *rawTacticsEvent) (bool, error) {
	switch ctx.kind {
	case eventMatchDefinition:
		if b.MatchID == "" && strings.TrimSpace(ev.MatchID) != "" {
			b.MatchID = ev.MatchID
		}
		return true, nil
	case eventMatchStart:
		return true, b.handleMatchStart(ctx.at, ev)
	case "LogGameStatePeriodic":
		return true, b.handleGameState(ctx.at, ev)
	case "LogPhaseChange":
		if ev.Phase != nil {
			b.currentPhase = ev.Phase
		}
		return true, nil
	case "LogPlayerPosition":
		if p := b.ensurePlayer(ev.Character); p != nil {
			p.UpdateFromChar(ev.Character, ctx.elapsed)
			p.InVehicle = ev.Vehicle != nil
		}
		return true, nil
	}
	return false, nil
}

func (b *tacticsBuilder) dispatchItemsAndHealth(ctx tacticsCtx, ev *rawTacticsEvent) (bool, error) {
	switch ctx.kind {
	case "LogItemPickup", "LogItemDrop", "LogItemPutToVehicleTrunk", "LogItemEquip", "LogItemUnequip", "LogItemUse":
		return true, b.handleItem(ctx, ev)
	case "LogItemPickupFromLootBox", "LogItemPickupFromCarepackage", "LogItemPickupFromVehicleTrunk":
		// Co-fires with LogItemPickup; ignore to avoid double-counting consumables.
		return true, nil
	case "LogArmorDestroy":
		if vic := b.ensurePlayer(ev.Victim); vic != nil {
			vic.AdjustGear(evItemID(ev.Item), false)
			b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "armor_destroy", ActorID: vic.AccountID, ActorTeam: vic.TeamID, Detail: evItemID(ev.Item)})
		}
		return true, nil
	case "LogHeal":
		if p := b.ensurePlayer(ev.Character); p != nil {
			p.UpdateFromChar(ev.Character, ctx.elapsed)
			b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "heal", ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: fmt.Sprintf("%.0f", ev.HealAmount)})
		}
		return true, nil
	}
	return false, nil
}

func (b *tacticsBuilder) dispatchCombatAndWorld(ctx tacticsCtx, ev *rawTacticsEvent) error {
	switch ctx.kind {
	case "LogPlayerUseThrowable", "LogPlayerAttack":
		return b.handleAttackOrThrowable(ctx, ev)
	case "LogWeaponFireCount":
		if p := b.ensurePlayer(ev.Character); p != nil {
			p.UpdateFromChar(ev.Character, ctx.elapsed)
			p.FireCount += ev.FireCount
			b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "fire_count", ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: fmt.Sprintf("%d", ev.FireCount)})
		}
	case "LogPlayerTakeDamage":
		b.handleDamage(ctx, ev)
	case "LogPlayerMakeGroggy":
		b.handleGroggy(ctx, ev)
	case "LogPlayerKill", "LogPlayerKillV2":
		b.handleKill(ctx, ev)
	case "LogPlayerRevive":
		b.handleRevive(ctx, ev)
	case "LogVehicleRide", "LogVehicleLeave":
		b.handleVehicle(ctx, ev)
	case "LogVehicleDestroy", "LogVaultStart", "LogCarePackageLand":
		b.handleWorldEvent(ctx, ev)
	}
	return nil
}

func (b *tacticsBuilder) ensurePlayer(ch *rawTacticsChar) *TacticsPlayerState {
	if ch == nil {
		return nil
	}
	id := strings.TrimSpace(ch.AccountID)
	if id == "" || ch.TeamID <= 0 {
		return nil
	}
	if p, ok := b.Players[id]; ok {
		return p
	}
	if len(b.Players) >= b.lim.players {
		return nil
	}
	p := newTacticsPlayer(id, ch.Name, ch.TeamID)
	b.Players[id] = p
	return p
}

func (b *tacticsBuilder) record(ev TacticsEvent) {
	if len(b.Timeline) >= b.lim.replayEvents {
		return
	}
	if p, ok := b.Players[ev.ActorID]; ok {
		snap := p.Snapshot()
		ev.ActorInventory = &snap
	}
	b.Timeline = append(b.Timeline, ev)
}

func (b *tacticsBuilder) handleMatchStart(at time.Time, ev *rawTacticsEvent) error {
	if strings.TrimSpace(ev.MapName) == "" {
		return errors.New("LogMatchStart missing mapName")
	}
	b.sawStart = true
	b.matchStartTime = at
	b.Start = at
	b.Map = ev.MapName
	for _, entry := range ev.Characters {
		ch := unwrapTacticsChar(entry)
		if p := b.ensurePlayer(ch); p != nil {
			b.startTeams[p.TeamID]++
		}
	}
	return nil
}

func unwrapTacticsChar(entry rawTacticsCharWrap) *rawTacticsChar {
	if entry.Character != nil {
		return entry.Character
	}
	return &rawTacticsChar{AccountID: entry.AccountID, Name: entry.Name, TeamID: entry.TeamID}
}

func (b *tacticsBuilder) handleGameState(at time.Time, ev *rawTacticsEvent) error {
	if ev.GameState == nil || len(b.Zones) >= b.lim.zoneSnapshots {
		return nil
	}
	safe, err := circle(ev.GameState.SafetyZonePosition, ev.GameState.SafetyZoneRadius)
	if err != nil {
		return err
	}
	next, err := circle(ev.GameState.PoisonGasWarningPosition, ev.GameState.PoisonGasWarningRadius)
	if err != nil {
		return err
	}
	phase := ev.GameState.Phase
	if phase == nil {
		phase = b.currentPhase
	}
	b.Zones = append(b.Zones, ZoneSnapshot{
		At: at, ElapsedTime: ev.GameState.ElapsedTime, NumAlivePlayers: ev.GameState.NumAlivePlayers,
		SafetyZone: safe, PoisonGasWarning: next, Phase: phase, IsGame: ev.Common.IsGame,
	})
	return nil
}
