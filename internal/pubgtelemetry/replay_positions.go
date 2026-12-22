package pubgtelemetry

import (
	"errors"
	"fmt"
	"time"
)

type rawLocation struct {
	X, Y, Z *float64
}

func (loc *rawLocation) decode() (*Location, error) {
	if loc == nil {
		return nil, nil
	}
	if loc.X == nil || loc.Y == nil || loc.Z == nil {
		return nil, errors.New("incomplete telemetry location")
	}
	return &Location{*loc.X, *loc.Y, *loc.Z}, nil
}

// Keep replay-only fields out of rawCharacter so Parse still ignores them.
type observedCharacter struct {
	rawCharacter
	TeamID      int `json:"teamId"`
	Location    *rawLocation
	Health      *float64
	IsAlive     *bool
	IsDBNO      bool
	IsInVehicle bool
}

type observation struct {
	At                                            string `json:"_D"`
	Character, Attacker, Victim, Killer, Finisher *observedCharacter
	ElapsedTime                                   float64
	NumAlivePlayers                               int
	Vehicle                                       *struct{ VehicleID, VehicleType string }
	AttackType                                    string
	Damage                                        float64
	DamageTypeCategory                            string
	ObjectType, ObjectTypeStatus                  string
}

var observationKinds = map[string]Kind{
	"LogPlayerPosition":    "position",
	"LogPlayerAttack":      Attack,
	"LogPlayerTakeDamage":  Damage,
	"LogObjectInteraction": Door,
	"LogPlayerRespawn":     Respawn,
	"LogPlayerRedeploy":    Respawn,
	eventParachuteLanding:  Landing,
	eventMakeGroggy:        Knock,
	eventPlayerKill:        Kill,
	eventPlayerKillV2:      Kill,
}

func isReplayEvent(name string) bool {
	if isRosterEvent(name) || name == "LogGameStatePeriodic" || name == "LogPhaseChange" {
		return true
	}
	_, ok := observationKinds[name]
	return ok
}

func (b *replayBuilder) collect(p *parser, name string, raw []byte) error {
	if isRosterEvent(name) {
		return b.collectRosterTeams(raw)
	}
	if name == "LogGameStatePeriodic" || name == "LogPhaseChange" {
		return b.collectZone(p.lim, name, raw)
	}
	kind, ok := observationKinds[name]
	if !ok {
		return nil
	}
	o, err := decodeEvent[observation](raw)
	if err != nil {
		return fmt.Errorf("decode %s: %w", name, err)
	}
	if kind == Door && o.ObjectType != "Door" {
		return nil
	}
	at, err := parseTimestamp(o.At)
	if err != nil {
		return err
	}
	record := recorder{p: p, at: at, kind: kind}
	if kind == "position" {
		return record.periodic(o)
	}
	return record.action(o)
}

type recorder struct {
	p    *parser
	at   time.Time
	kind Kind
}

func (r recorder) save(id string, sample Position) error {
	b := r.p.replay
	if b.samples >= r.p.lim.positionSamples {
		return errors.New("telemetry position sample count exceeds limit")
	}
	b.samples++
	b.Tracks[id] = append(b.Tracks[id], sample)
	return nil
}

func (ch *observedCharacter) position(at time.Time) (Position, error) {
	loc, err := ch.Location.decode()
	if err != nil {
		return Position{}, err
	}
	p := Position{At: at, Alive: ch.Health == nil || *ch.Health > 0 || ch.IsDBNO, DBNO: ch.IsDBNO, InVehicle: ch.IsInVehicle}
	if ch.IsAlive != nil {
		p.Alive = *ch.IsAlive
	}
	if loc != nil {
		p.Location = *loc
	}
	p.Missing = p.Location == (Location{})
	return p, nil
}

func (r recorder) periodic(o observation) error {
	if o.Character == nil {
		return errors.New("missing position character")
	}
	who, err := requiredPlayer(&o.Character.rawCharacter, "position")
	if err != nil {
		return err
	}
	if err := r.p.indexReplayPlayer(who); err != nil {
		return err
	}
	r.p.replay.saveTeam(who.ID, o.Character.TeamID)
	sample, err := o.Character.position(r.at)
	if err != nil {
		return err
	}
	sample.ElapsedTime = o.ElapsedTime
	sample.NumAlivePlayers = o.NumAlivePlayers
	if o.Vehicle != nil {
		sample.InVehicle = true
		sample.VehicleID = o.Vehicle.VehicleID
		sample.VehicleType = o.Vehicle.VehicleType
	}
	return r.save(who.ID, sample)
}

func (r recorder) observe(ch *observedCharacter, victim bool) (Player, *Location, error) {
	if ch == nil {
		return Player{}, nil, nil
	}
	player, err := optionalPlayer(&ch.rawCharacter, "event")
	if err != nil || player.ID == "" {
		return Player{}, nil, err
	}
	if err := r.p.indexReplayPlayer(player); err != nil {
		return Player{}, nil, err
	}
	r.p.replay.saveTeam(player.ID, ch.TeamID)
	point, err := ch.position(r.at)
	if err != nil || point.Missing {
		return player, nil, err
	}
	point.Source = EventPosition
	if victim && r.kind == Kill {
		point.Alive = false
	}
	return player, &point.Location, r.save(player.ID, point)
}

func (r recorder) actor(o observation) *observedCharacter {
	actor := o.Attacker
	switch r.kind {
	case Door, Landing, Respawn:
		actor = o.Character
	case Kill:
		actor = o.Finisher
		if actor == nil || actor.AccountID == "" {
			actor = o.Killer
		}
	}
	return actor
}

func (r recorder) action(o observation) error {
	a, loc, err := r.observe(r.actor(o), false)
	if err != nil {
		return err
	}
	v, target, err := r.observe(o.Victim, true)
	if err != nil {
		return err
	}
	switch r.kind {
	case Knock, Kill, Landing:
		return nil // Already recorded in Match.Events.
	case Damage:
		if v.ID == "" {
			return errors.New("missing damage victim")
		}
	default:
		if a.ID == "" {
			return errors.New("missing replay actor")
		}
	}
	b := r.p.replay
	if len(b.Events)+len(b.phases) >= r.p.lim.replayEvents {
		return errors.New("telemetry replay event count exceeds limit")
	}
	b.Events = append(b.Events, ReplayEvent{
		At: r.at, Kind: r.kind, Attacker: a, Victim: v, AttackerLocation: loc, VictimLocation: target,
		AttackType: o.AttackType, Damage: o.Damage, DamageType: o.DamageTypeCategory, DoorStatus: o.ObjectTypeStatus,
	})
	return nil
}
