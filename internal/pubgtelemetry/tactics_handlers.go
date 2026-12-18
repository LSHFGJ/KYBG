package pubgtelemetry

import (
	"fmt"
	"time"
)

type tacticsCtx struct {
	kind    string
	at      time.Time
	elapsed float64
}

func evItemID(item *rawTacticsItem) string {
	if item == nil {
		return ""
	}
	return item.ItemID
}

func evItemStack(item *rawTacticsItem) int {
	if item == nil || item.StackCount < 1 {
		return 1
	}
	return item.StackCount
}

func (b *tacticsBuilder) handleItem(ctx tacticsCtx, ev *rawTacticsEvent) error {
	p := b.ensurePlayer(ev.Character)
	if p == nil {
		return nil
	}
	p.UpdateFromChar(ev.Character, ctx.elapsed)
	id, stack := evItemID(ev.Item), evItemStack(ev.Item)
	switch ctx.kind {
	case "LogItemPickup":
		p.AdjustConsumable(id, stack)
		b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "pickup", ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: id})
	case "LogItemDrop", "LogItemPutToVehicleTrunk":
		p.AdjustConsumable(id, -stack)
		b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "drop", ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: id})
	case "LogItemEquip", "LogItemUnequip":
		p.AdjustGear(id, ctx.kind == "LogItemEquip")
		evKind := "unequip"
		if ctx.kind == "LogItemEquip" {
			evKind = "equip"
		}
		b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: evKind, ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: id})
	case "LogItemUse":
		key, isAid := p.UseItem(id, stack)
		evKind, detail := "use", id
		if isAid {
			evKind, detail = "heal", key
		}
		b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: evKind, ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: detail})
	}
	return nil
}

func (b *tacticsBuilder) handleAttackOrThrowable(ctx tacticsCtx, ev *rawTacticsEvent) error {
	p := b.ensurePlayer(ev.Attacker)
	if p == nil {
		return nil
	}
	p.UpdateFromChar(ev.Attacker, ctx.elapsed)
	wname := evItemID(ev.Weapon)
	evKind := "attack"
	if ctx.kind == "LogPlayerUseThrowable" {
		p.AdjustConsumable(wname, -1)
		evKind = "throwable"
	}
	b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: evKind, ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: wname})
	return nil
}

func (b *tacticsBuilder) handleDamage(ctx tacticsCtx, ev *rawTacticsEvent) {
	atk := b.ensurePlayer(ev.Attacker)
	vic := b.ensurePlayer(ev.Victim)
	var hb float64
	if vic != nil {
		vic.UpdateFromChar(ev.Victim, ctx.elapsed)
		hb = vic.HealthBefore(ctx.elapsed)
	}
	if atk == nil || vic == nil || atk.TeamID == vic.TeamID || ev.Damage <= 0 {
		return
	}
	atk.UpdateFromChar(ev.Attacker, ctx.elapsed)
	atk.TotalDamage += ev.Damage
	if weaponClass(ev.DamageCauserName) != "" {
		atk.TotalGunHits++
		if ev.DamageReason == "HeadShot" {
			atk.HeadshotHits++
		}
	}
	b.record(TacticsEvent{
		At: ctx.at, Elapsed: ctx.elapsed, Kind: "damage",
		ActorID: atk.AccountID, ActorTeam: atk.TeamID,
		TargetID: vic.AccountID, TargetTeam: vic.TeamID,
		Detail: ev.DamageCauserName, Damage: ev.Damage, HealthBefore: hb,
	})
}

func (b *tacticsBuilder) handleGroggy(ctx tacticsCtx, ev *rawTacticsEvent) {
	atk := b.ensurePlayer(ev.Attacker)
	vic := b.ensurePlayer(ev.Victim)
	var hb float64
	if vic != nil {
		vic.UpdateFromChar(ev.Victim, ctx.elapsed)
		hb = vic.HealthBefore(ctx.elapsed)
		vic.Groggy = true
	}
	if atk == nil || vic == nil || atk.TeamID == vic.TeamID {
		return
	}
	b.record(TacticsEvent{
		At: ctx.at, Elapsed: ctx.elapsed, Kind: "knock",
		ActorID: atk.AccountID, ActorTeam: atk.TeamID,
		TargetID: vic.AccountID, TargetTeam: vic.TeamID,
		Detail: ev.DamageCauserName, HealthBefore: hb,
	})
}

func (b *tacticsBuilder) handleKill(ctx tacticsCtx, ev *rawTacticsEvent) {
	vic := b.ensurePlayer(ev.Victim)
	killerChar := ev.Killer
	if killerChar == nil {
		killerChar = ev.Finisher
	}
	killer := b.ensurePlayer(killerChar)
	var hb float64
	if vic != nil {
		vic.UpdateFromChar(ev.Victim, ctx.elapsed)
		hb = vic.HealthBefore(ctx.elapsed)
		vic.Alive, vic.Groggy, vic.Health = false, false, 0.0
	}
	if killer == nil || vic == nil || killer.TeamID == vic.TeamID {
		return
	}
	killer.Kills++
	distM, reason := resolveKillMeta(ev)
	if distM >= 180.0 && reason == "HeadShot" {
		killer.LongHSKills++
	}
	b.record(TacticsEvent{
		At: ctx.at, Elapsed: ctx.elapsed, Kind: "kill",
		ActorID: killer.AccountID, ActorTeam: killer.TeamID,
		TargetID: vic.AccountID, TargetTeam: vic.TeamID,
		Detail: fmt.Sprintf("%.0fm", distM), DistanceM: distM, HealthBefore: hb,
	})
}

func resolveKillMeta(ev *rawTacticsEvent) (float64, string) {
	distCM, reason := ev.Distance, ev.DamageReason
	if ev.FinishDamageInfo != nil {
		if ev.FinishDamageInfo.Distance > 0 {
			distCM = ev.FinishDamageInfo.Distance
		}
		if ev.FinishDamageInfo.DamageReason != "" {
			reason = ev.FinishDamageInfo.DamageReason
		}
	}
	return distCM / 100.0, reason
}

func (b *tacticsBuilder) handleRevive(ctx tacticsCtx, ev *rawTacticsEvent) {
	rev := b.ensurePlayer(ev.Reviver)
	vic := b.ensurePlayer(ev.Victim)
	if vic != nil {
		vic.Groggy = false
	}
	if rev == nil {
		return
	}
	targetID, targetTeam := "", 0
	if vic != nil {
		targetID, targetTeam = vic.AccountID, vic.TeamID
	}
	b.record(TacticsEvent{
		At: ctx.at, Elapsed: ctx.elapsed, Kind: "revive",
		ActorID: rev.AccountID, ActorTeam: rev.TeamID,
		TargetID: targetID, TargetTeam: targetTeam,
	})
}

func (b *tacticsBuilder) handleVehicle(ctx tacticsCtx, ev *rawTacticsEvent) {
	p := b.ensurePlayer(ev.Character)
	if p == nil {
		return
	}
	p.InVehicle = ctx.kind == "LogVehicleRide"
	evKind := "vehicle_leave"
	if p.InVehicle {
		evKind = "vehicle_ride"
	}
	detail := ""
	if ev.Vehicle != nil {
		detail = ev.Vehicle.VehicleType
	}
	b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: evKind, ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: detail})
}

func (b *tacticsBuilder) handleWorldEvent(ctx tacticsCtx, ev *rawTacticsEvent) {
	switch ctx.kind {
	case "LogVehicleDestroy":
		if p := b.ensurePlayer(ev.Attacker); p != nil {
			detail := ""
			if ev.Vehicle != nil {
				detail = ev.Vehicle.VehicleType
			}
			b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "vehicle_destroy", ActorID: p.AccountID, ActorTeam: p.TeamID, Detail: detail})
		}
	case "LogVaultStart":
		if p := b.ensurePlayer(ev.Character); p != nil {
			p.UpdateFromChar(ev.Character, ctx.elapsed)
			b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "vault", ActorID: p.AccountID, ActorTeam: p.TeamID})
		}
	case "LogCarePackageLand":
		var loc *Location
		if ev.Location != nil {
			loc, _ = ev.Location.decode()
		}
		b.record(TacticsEvent{At: ctx.at, Elapsed: ctx.elapsed, Kind: "care_package_land", Location: loc})
	}
}
