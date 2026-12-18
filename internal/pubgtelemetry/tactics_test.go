package pubgtelemetry

import (
	"fmt"
	"strings"
	"testing"
)

func buildSquadMatchStart(teams, teamSize int) string {
	var chars []string
	for t := 1; t <= teams; t++ {
		for m := 1; m <= teamSize; m++ {
			id := fmt.Sprintf("account.t%d_p%d", t, m)
			chars = append(chars, fmt.Sprintf(`{"character":{"accountId":"%s","name":"P%d_%d","teamId":%d}}`, id, t, m, t))
		}
	}
	return fmt.Sprintf(`{"_T":"LogMatchStart","_D":"2026-01-01T00:00:00Z","mapName":"Baltic_Main","characters":[%s]}`, strings.Join(chars, ","))
}

func TestParseTacticsLootNoDoubleCountAndItemUse(t *testing.T) {
	stream := `[` + buildSquadMatchStart(12, 4) + `,
	{"_T":"LogItemPickup","_D":"2026-01-01T00:00:10Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Heal_FirstAid_C","stackCount":3}},
	{"_T":"LogItemPickupFromLootBox","_D":"2026-01-01T00:00:10Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Heal_FirstAid_C","stackCount":3}},
	{"_T":"LogItemPickupFromCarepackage","_D":"2026-01-01T00:00:11Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Weapon_Grenade_C","stackCount":2}},
	{"_T":"LogItemPickup","_D":"2026-01-01T00:00:11Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Weapon_Grenade_C","stackCount":2}},
	{"_T":"LogItemPickupFromVehicleTrunk","_D":"2026-01-01T00:00:12Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Heal_Bandage_C","stackCount":5}},
	{"_T":"LogItemUse","_D":"2026-01-01T00:00:15Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Heal_FirstAid_C","stackCount":3}},
	{"_T":"LogPlayerUseThrowable","_D":"2026-01-01T00:00:20Z","attacker":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"weapon":{"itemId":"Item_Weapon_Grenade_C"}}
	]`
	rep, err := ParseTactics(strings.NewReader(stream))
	if err != nil {
		t.Fatalf("ParseTactics failed: %v", err)
	}
	p := rep.Players["account.t1_p1"]
	if p.Aids["firstaid"] != 2 {
		t.Fatalf("firstaid = %d, want 2 (no double count + LogItemUse max(0,3-1))", p.Aids["firstaid"])
	}
	if p.Aids["bandage"] != 0 {
		t.Fatalf("bandage = %d, want 0 (LogItemPickupFromVehicleTrunk alone must not add)", p.Aids["bandage"])
	}
	if p.Throwables["grenade"] != 1 {
		t.Fatalf("grenade = %d, want 1 (2 picked up - 1 thrown)", p.Throwables["grenade"])
	}
	if p.InventoryConfidence() != 1.0 {
		t.Fatalf("confidence = %v, want 1.0", p.InventoryConfidence())
	}
}

func TestParseTacticsArmorDestroyAndConfidenceClamp(t *testing.T) {
	stream := `[` + buildSquadMatchStart(10, 4) + `,
	{"_T":"LogItemEquip","_D":"2026-01-01T00:00:05Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Head_G_01_Lv3_C"}},
	{"_T":"LogItemEquip","_D":"2026-01-01T00:00:06Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Armor_D_01_Lv2_C"}},
	{"_T":"LogItemEquip","_D":"2026-01-01T00:00:07Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Back_F_01_Lv3_C"}},
	{"_T":"LogArmorDestroy","_D":"2026-01-01T00:00:25Z","victim":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Head_G_01_Lv3_C"}},
	{"_T":"LogItemUnequip","_D":"2026-01-01T00:00:26Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Back_F_01_Lv3_C"}},
	{"_T":"LogItemDrop","_D":"2026-01-01T00:00:30Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"item":{"itemId":"Item_Weapon_SmokeBomb_C","stackCount":1}}
	]`
	rep, err := ParseTactics(strings.NewReader(stream))
	if err != nil {
		t.Fatalf("ParseTactics failed: %v", err)
	}
	p := rep.Players["account.t1_p1"]
	if p.HelmetLv != 0 || p.VestLv != 2 || p.BackpackLv != 0 {
		t.Fatalf("gear = (H:%d V:%d B:%d), want (0, 2, 0)", p.HelmetLv, p.VestLv, p.BackpackLv)
	}
	if p.Throwables["smoke"] != 0 {
		t.Fatalf("smoke = %d, want clamped 0", p.Throwables["smoke"])
	}
	if p.InventoryConfidence() >= 1.0 {
		t.Fatalf("confidence = %v, want < 1.0 after underflow", p.InventoryConfidence())
	}
}

func TestParseTacticsHealthBeforeWindow(t *testing.T) {
	stream := `[` + buildSquadMatchStart(10, 4) + `,
	{"_T":"LogPlayerPosition","_D":"2026-01-01T00:00:01Z","elapsedTime":1.0,"character":{"accountId":"account.t2_p1","name":"P2_1","teamId":2,"health":100,"location":{"x":100,"y":200,"z":50}}},
	{"_T":"LogPlayerPosition","_D":"2026-01-01T00:00:10Z","elapsedTime":10.0,"character":{"accountId":"account.t2_p1","name":"P2_1","teamId":2,"health":76.5,"location":{"x":110,"y":210,"z":50}}},
	{"_T":"LogPlayerPosition","_D":"2026-01-01T00:00:14Z","elapsedTime":14.0,"character":{"accountId":"account.t2_p1","name":"P2_1","teamId":2,"health":0,"location":{"x":110,"y":210,"z":50}}},
	{"_T":"LogPlayerTakeDamage","_D":"2026-01-01T00:00:15Z","attacker":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"victim":{"accountId":"account.t2_p1","name":"P2_1","teamId":2,"health":0},"damage":76.5,"damageCauserName":"WeapHK416_C","damageReason":"HeadShot"}
	]`
	rep, err := ParseTactics(strings.NewReader(stream))
	if err != nil {
		t.Fatalf("ParseTactics failed: %v", err)
	}
	var dmgEv *TacticsEvent
	for i := range rep.Timeline {
		if rep.Timeline[i].Kind == "damage" {
			dmgEv = &rep.Timeline[i]
			break
		}
	}
	if dmgEv == nil {
		t.Fatal("expected damage event in timeline")
	}
	if dmgEv.HealthBefore != 76.5 {
		t.Fatalf("HealthBefore = %v, want 76.5 (from 5s earlier, ignoring 0.0)", dmgEv.HealthBefore)
	}
}

func TestParseTacticsHygieneMalformedVsValidSquads(t *testing.T) {
	soloStream := `[` + buildSquadMatchStart(15, 1) + `]`
	soloRep, err := ParseTactics(strings.NewReader(soloStream))
	if err != nil {
		t.Fatalf("solo ParseTactics failed: %v", err)
	}
	if !soloRep.Hygiene.MalformedSquads {
		t.Fatalf("expected MalformedSquads=true for solo match, got %+v", soloRep.Hygiene)
	}

	squadStream := `[` + buildSquadMatchStart(16, 4) + `]`
	squadRep, err := ParseTactics(strings.NewReader(squadStream))
	if err != nil {
		t.Fatalf("squad ParseTactics failed: %v", err)
	}
	if squadRep.Hygiene.MalformedSquads || squadRep.Hygiene.StartTeams != 16 || squadRep.Hygiene.FullSquadRatio != 1.0 {
		t.Fatalf("unexpected squad hygiene: %+v", squadRep.Hygiene)
	}
}

func TestParseTacticsFlaggedAccountsAndWorldEvents(t *testing.T) {
	var evs []string
	evs = append(evs, buildSquadMatchStart(12, 4))
	evs = append(evs, `{"_T":"LogPhaseChange","_D":"2026-01-01T00:00:05Z","phase":1}`)
	evs = append(evs, `{"_T":"LogGameStatePeriodic","_D":"2026-01-01T00:00:10Z","gameState":{"elapsedTime":10,"numAlivePlayers":48,"safetyZonePosition":{"x":1000,"y":1000,"z":0},"safetyZoneRadius":5000}}`)
	evs = append(evs, `{"_T":"LogWeaponFireCount","_D":"2026-01-01T00:00:11Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"fireCount":12}`)
	evs = append(evs, `{"_T":"LogVaultStart","_D":"2026-01-01T00:00:12Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1}}`)
	evs = append(evs, `{"_T":"LogVehicleRide","_D":"2026-01-01T00:00:13Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"vehicle":{"vehicleType":"WheeledVehicle"}}`)
	evs = append(evs, `{"_T":"LogVehicleLeave","_D":"2026-01-01T00:00:14Z","character":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"vehicle":{"vehicleType":"WheeledVehicle"}}`)
	evs = append(evs, `{"_T":"LogVehicleDestroy","_D":"2026-01-01T00:00:15Z","attacker":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"vehicle":{"vehicleType":"WheeledVehicle"}}`)
	evs = append(evs, `{"_T":"LogCarePackageLand","_D":"2026-01-01T00:00:16Z","location":{"x":2000,"y":3000,"z":100}}`)
	evs = append(evs, `{"_T":"LogPlayerMakeGroggy","_D":"2026-01-01T00:00:17Z","attacker":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"victim":{"accountId":"account.t2_p1","name":"P2_1","teamId":2},"damageCauserName":"WeapKar98k_C"}`)
	evs = append(evs, `{"_T":"LogPlayerRevive","_D":"2026-01-01T00:00:18Z","reviver":{"accountId":"account.t2_p2","name":"P2_2","teamId":2},"victim":{"accountId":"account.t2_p1","name":"P2_1","teamId":2}}`)
	for i := 0; i < 4; i++ {
		evs = append(evs, fmt.Sprintf(`{"_T":"LogPlayerKillV2","_D":"2026-01-01T00:00:%02dZ","killer":{"accountId":"account.t1_p1","name":"P1_1","teamId":1},"victim":{"accountId":"ai.bot%d","name":"Bot%d","teamId":99},"finishDamageInfo":{"distance":25000,"damageReason":"HeadShot"}}`, 20+i, i, i))
	}
	rep, err := ParseTactics(strings.NewReader("[" + strings.Join(evs, ",") + "]"))
	if err != nil {
		t.Fatalf("ParseTactics failed: %v", err)
	}
	if !rep.Hygiene.HasAnomaly || len(rep.Hygiene.FlaggedAccounts) != 1 {
		t.Fatalf("expected 1 flagged account for 4 long HS kills, got %+v", rep.Hygiene)
	}
	if rep.Hygiene.BotRatio <= 0 {
		t.Fatalf("expected BotRatio > 0, got %v", rep.Hygiene.BotRatio)
	}
	if len(rep.Zones) != 1 || rep.Zones[0].Phase == nil || *rep.Zones[0].Phase != 1 {
		t.Fatalf("unexpected zones: %+v", rep.Zones)
	}
}
