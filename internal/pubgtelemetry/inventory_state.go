package pubgtelemetry

import (
	"maps"
	"math"
	"strings"
)

var weaponClassTokens = []struct {
	cls    string
	tokens []string
}{
	{"AR", []string{"HK416", "AK47", "Beryl", "AUG", "SCAR", "M16A4", "G36C", "QBZ", "K2", "ACE32", "FAMAS", "Groza", "Mk47"}},
	{"SR", []string{"Kar98k", "M24", "AWM", "Mosin", "Lynx", "Win94"}},
	{"DMR", []string{"Mini14", "SKS", "SLR", "Mk14", "Mk12", "QBU", "VSS", "Dragunov"}},
	{"SMG", []string{"UMP", "Vector", "UZI", "Bizon", "MP5K", "Thompson", "P90", "JS9", "MP9"}},
	{"SHOTGUN", []string{"S12K", "S1897", "S686", "DBS", "OriginS12", "Sawnoff"}},
}

var throwableTokens = []struct{ token, key string }{
	{"Grenade", "grenade"},
	{"SmokeBomb", "smoke"},
	{"FlashBang", "flashbang"},
	{"Molotov", "molotov"},
	{"BluezoneGrenade", "bluezone_grenade"},
	{"C4", "grenade"},
}

var aidTokens = []struct{ token, key string }{
	{"Bandage", "bandage"},
	{"FirstAid", "firstaid"},
	{"MedKit", "medkit"},
	{"PainKiller", "painkiller"},
	{"EnergyDrink", "energydrink"},
	{"Adrenaline", "adrenaline"},
}

var gearTokens = []struct{ token, slot string }{
	{"Head_", "helmet"},
	{"Armor_", "vest"},
	{"Back_", "backpack"},
}

func weaponClass(causer string) string {
	for _, entry := range weaponClassTokens {
		for _, tok := range entry.tokens {
			if strings.Contains(causer, tok) {
				return entry.cls
			}
		}
	}
	return ""
}

func classifyItem(itemID string) (string, string, int) {
	if itemID == "" {
		return "", "", 0
	}
	for _, t := range throwableTokens {
		if strings.Contains(itemID, t.token) {
			return "throwable", t.key, 1
		}
	}
	for _, a := range aidTokens {
		if strings.Contains(itemID, a.token) {
			return "aid", a.key, 1
		}
	}
	return classifyGear(itemID)
}

func classifyGear(itemID string) (string, string, int) {
	for _, g := range gearTokens {
		if strings.Contains(itemID, g.token) {
			return "gear", g.slot, parseGearLevel(itemID)
		}
	}
	return "", "", 0
}

func parseGearLevel(itemID string) int {
	if strings.Contains(itemID, "_Lv3_") {
		return 3
	}
	if strings.Contains(itemID, "_Lv2_") {
		return 2
	}
	return 1
}

func newTacticsPlayer(id, name string, teamID int) *TacticsPlayerState {
	return &TacticsPlayerState{
		AccountID: id,
		Name:      name,
		TeamID:    teamID,
		Health:    100.0,
		Alive:     true,
		Throwables: map[string]int{
			"grenade": 0, "smoke": 0, "flashbang": 0, "molotov": 0, "bluezone_grenade": 0,
		},
		Aids: map[string]int{
			"bandage": 0, "firstaid": 0, "medkit": 0, "painkiller": 0, "energydrink": 0, "adrenaline": 0,
		},
	}
}

// AdjustConsumable applies a signed delta to throwables or aids, clamping at zero
// and recording an inventory anomaly whenever underflow occurs.
func (p *TacticsPlayerState) AdjustConsumable(itemID string, delta int) {
	cat, key, _ := classifyItem(itemID)
	if key == "" || (cat != "throwable" && cat != "aid") {
		return
	}
	p.InvEvents++
	bucket := p.Aids
	if cat == "throwable" {
		bucket = p.Throwables
	}
	nxt := bucket[key] + delta
	if nxt < 0 {
		p.InvAnomalies++
		nxt = 0
	}
	bucket[key] = nxt
}

// UseItem calibrates aid counts using PUBG's pre-use stackCount (max(0, stackCount-1))
// or decrements non-aid consumables by 1.
func (p *TacticsPlayerState) UseItem(itemID string, stackCount int) (string, bool) {
	cat, key, _ := classifyItem(itemID)
	if cat == "aid" && key != "" {
		p.InvEvents++
		if stackCount >= 1 {
			p.Aids[key] = max(0, stackCount-1)
		} else {
			p.Aids[key] = max(0, p.Aids[key]-1)
		}
		return key, true
	}
	p.AdjustConsumable(itemID, -1)
	return key, false
}

// AdjustGear updates helmet, vest, or backpack levels on equip, unequip, or destroy.
func (p *TacticsPlayerState) AdjustGear(itemID string, equip bool) {
	cat, slot, lvl := classifyItem(itemID)
	if cat != "gear" || slot == "" {
		return
	}
	switch slot {
	case "helmet":
		p.HelmetLv = nextGearLevel(p.HelmetLv, lvl, equip)
	case "vest":
		p.VestLv = nextGearLevel(p.VestLv, lvl, equip)
	case "backpack":
		p.BackpackLv = nextGearLevel(p.BackpackLv, lvl, equip)
	}
}

func nextGearLevel(current, lvl int, equip bool) int {
	if equip {
		return max(current, lvl)
	}
	if current == lvl {
		return 0
	}
	return current
}

// InventoryConfidence returns a score in [0.1, 1.0] reflecting consumable tracking consistency.
func (p *TacticsPlayerState) InventoryConfidence() float64 {
	if p.InvEvents == 0 {
		return 1.0
	}
	score := 1.0 - float64(p.InvAnomalies)/float64(p.InvEvents)
	return math.Round(max(0.1, score)*100) / 100
}

// Snapshot returns a copy of the player's current gear and consumable counts.
func (p *TacticsPlayerState) Snapshot() InventorySnapshot {
	return InventorySnapshot{
		HelmetLv:   p.HelmetLv,
		VestLv:     p.VestLv,
		BackpackLv: p.BackpackLv,
		Throwables: maps.Clone(p.Throwables),
		Aids:       maps.Clone(p.Aids),
		Confidence: p.InventoryConfidence(),
	}
}

// RecordHealth updates current health and appends to the 12-sample sliding window
// at >= 1s intervals when health is positive.
func (p *TacticsPlayerState) RecordHealth(elapsed, hp float64) {
	p.Health = hp
	if hp <= 0.0 {
		return
	}
	n := len(p.HealthHist)
	if n > 0 && elapsed-p.HealthHist[n-1].Elapsed < 1.0 {
		return
	}
	p.HealthHist = append(p.HealthHist, HealthSample{Elapsed: elapsed, Health: hp})
	if len(p.HealthHist) > 12 {
		p.HealthHist = p.HealthHist[len(p.HealthHist)-12:]
	}
}

// HealthBefore returns the latest positive health observed 2s-15s before elapsed,
// falling back to earlier positive samples or current health to avoid post-knock 0.0.
func (p *TacticsPlayerState) HealthBefore(elapsed float64) float64 {
	for i := len(p.HealthHist) - 1; i >= 0; i-- {
		dt := elapsed - p.HealthHist[i].Elapsed
		if dt >= 2.0 && dt <= 15.0 && p.HealthHist[i].Health > 0.0 {
			return math.Round(p.HealthHist[i].Health*10) / 10
		}
	}
	for i := len(p.HealthHist) - 1; i >= 0; i-- {
		if p.HealthHist[i].Elapsed < elapsed && p.HealthHist[i].Health > 0.0 {
			return math.Round(p.HealthHist[i].Health*10) / 10
		}
	}
	return math.Round(p.Health*10) / 10
}

// UpdateFromChar refreshes health, bluezone status, and location from a raw character block.
func (p *TacticsPlayerState) UpdateFromChar(ch *rawTacticsChar, elapsed float64) {
	if ch == nil {
		return
	}
	if ch.Health != nil {
		p.RecordHealth(elapsed, *ch.Health)
	}
	if ch.IsInBlueZone != nil {
		p.InBlueZone = *ch.IsInBlueZone
	}
	if ch.Location != nil {
		if loc, err := ch.Location.decode(); err == nil && loc != nil {
			if loc.X != 0 || loc.Y != 0 || loc.Z != 0 {
				p.Location, p.HasLoc, p.LastLocT = *loc, true, elapsed
			}
		}
	}
}
