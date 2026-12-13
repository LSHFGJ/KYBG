package pubgtelemetry

import (
	"reflect"
	"strings"
	"testing"
	"testing/iotest"
)

const (
	matchOpen  = `{"_T":"LogMatchStart","_D":"2026-01-01T00:00:00Z","mapName":"Baltic_Main"}`
	matchClose = `{"_T":"LogMatchEnd","_D":"2026-01-01T00:10:00Z"}`
	first      = `{"accountId":"p1","name":"One","location":{"x":125.5,"y":-200,"z":300},"isInVehicle":true}`
	second     = `{"accountId":"p2","name":"Two","location":{"X":2,"Y":4,"Z":6}}`
	position   = `{"_T":"LogPlayerPosition","_D":"2026-01-01T00:00:05Z","elapsedTime":4.5,"numAlivePlayers":80,"character":` + first + `,
	"vehicle":{"vehicleId":"v","vehicleType":"Car"}}`
	damage = `{"_T":"LogPlayerTakeDamage","_D":"2026-01-01T00:00:02Z","attacker":` + first + `,"victim":` + second + `,"damage":15.5}`
	zone   = `{"_T":"LogGameStatePeriodic","_D":"2026-01-01T00:00:10Z","gameState":{"elapsedTime":10,"numAlivePlayers":77,
	"safetyZonePosition":{"x":1,"y":2,"z":3},"safetyZoneRadius":12.5,
	"poisonGasWarningPosition":{"x":4,"y":5,"z":0},"poisonGasWarningRadius":6}}`
)

func array(events ...string) string {
	return "[" + matchOpen + ", " + strings.Join(events, ", ") + ", " + matchClose + "]"
}

func readReplay(t *testing.T, input string) Replay {
	t.Helper()
	got, err := ParseReplay(iotest.OneByteReader(strings.NewReader(input)))
	if err != nil {
		t.Fatal(err)
	}
	return got
}

func TestReplayPositionsAndActions(t *testing.T) {
	got := readReplay(t, array(position, damage,
		`{"_T":"LogObjectInteraction","_D":"2026-01-01T00:00:03Z","character":`+first+`,"objectType":"Door","objectTypeStatus":"Opening"}`,
		`{"_T":"LogObjectInteraction","objectType":"VendingMachine"}`,
		`{"_T":"LogPlayerAttack","_D":"2026-01-01T00:00:01Z","attacker":`+first+`,"attackType":"Weapon"}`,
		`{"_T":"LogPlayerTakeDamage","_D":"2026-01-01T00:00:06Z","attacker":null,"victim":`+second+`}`,
		`{"_T":"Future"}`))
	if len(got.Players) != 2 || len(got.Events) != 4 || len(got.Match.Events) != 0 {
		t.Fatal(got)
	}
	checkPeriodic(t, got)
	checkActions(t, got)
}

func checkPeriodic(t *testing.T, got Replay) {
	t.Helper()
	tr := got.Tracks["p1"]
	if len(tr) != 4 || tr[0].Source != EventPosition || tr[0].At.Second() != 1 {
		t.Fatal(tr)
	}
	checkContext(t, tr[3])
}

func checkContext(t *testing.T, p Position) {
	t.Helper()
	if p.Source != Periodic || p.ElapsedTime != 4.5 || p.NumAlivePlayers != 80 || !p.Alive {
		t.Fatal(p)
	}
	if !p.InVehicle || p.VehicleID != "v" || p.VehicleType != "Car" {
		t.Fatal(p)
	}
	if p.Location != (Location{125.5, -200, 300}) {
		t.Fatal(p)
	}
}

func checkActions(t *testing.T, got Replay) {
	t.Helper()
	want := Location{125.5, -200, 300}
	if got.Events[0].Kind != Attack || *got.Events[0].AttackerLocation != want {
		t.Fatal(got.Events)
	}
	hit := got.Events[1]
	if hit.Kind != Damage || hit.Attacker.ID != "p1" || hit.Victim.ID != "p2" || hit.Damage != 15.5 {
		t.Fatal(hit)
	}
	if *hit.VictimLocation != (Location{2, 4, 6}) || *hit.AttackerLocation != want {
		t.Fatal(hit)
	}
}

func TestReplayCombatAndLandmarks(t *testing.T) {
	got := readReplay(t, array(
		`{"_T":"LogMatchDefinition","_D":"2026-01-01T00:00:00Z","MatchId":"m"}`,
		`{"_T":"LogPlayerKillV2","_D":"2026-01-01T00:00:03Z","victim":`+second+`,"killer":`+first+`,"finisher":`+first+`}`,
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:01Z","character":`+first+`}`,
		`{"_T":"LogPlayerMakeGroggy","_D":"2026-01-01T00:00:02Z","victim":`+second+`,"attacker":`+first+`}`,
		`{"_T":"LogPlayerKill","_D":"2026-01-01T00:00:04Z","victim":`+first+`}`))
	m := got.Match
	if m.ID != "m" || m.Map != "Baltic_Main" || m.End.Minute() != 10 || len(m.Events) != 4 {
		t.Fatal(m)
	}
	for i, want := range []Kind{Landing, Knock, Kill, Kill} {
		if m.Events[i].Kind != want {
			t.Fatal(m.Events)
		}
	}
	checkEliminations(t, got)
}

func checkEliminations(t *testing.T, got Replay) {
	t.Helper()
	m := got.Match
	if m.Events[2].Finisher.ID != "p1" || len(got.Tracks["p1"]) != 4 || got.Tracks["p1"][3].Alive {
		t.Fatal(got.Tracks)
	}
	if len(got.Tracks["p2"]) != 2 || got.Tracks["p2"][1].Alive {
		t.Fatal(got.Tracks)
	}
}

func TestReplayZones(t *testing.T) {
	later := strings.Replace(zone, "00:00:10", "00:00:20", 1)
	later = strings.Replace(later, `"elapsedTime":10`, `"phase":4`, 1)
	got := readReplay(t, array(later, zone, `{"_T":"LogPhaseChange","_D":"2026-01-01T00:00:05Z","phase":3}`))
	if len(got.Zones) != 2 || *got.Zones[0].Phase != 3 || *got.Zones[1].Phase != 4 {
		t.Fatal(got.Zones)
	}
	z := got.Zones[0]
	if z.ElapsedTime != 10 || z.NumAlivePlayers != 77 || *z.SafetyZone != (Circle{Location{1, 2, 3}, 12.5}) {
		t.Fatal(z)
	}
	if *z.PoisonGasWarning != (Circle{Location{4, 5, 0}, 6}) {
		t.Fatal(z)
	}
	noWarning := strings.Replace(zone, `"poisonGasWarningRadius":6`, `"poisonGasWarningRadius":0`, 1)
	z = readReplay(t, array(noWarning)).Zones[0]
	if z.Phase != nil || z.PoisonGasWarning != nil {
		t.Fatal(z)
	}
}

func TestReplayGapsAndDBNO(t *testing.T) {
	input := array(
		strings.Replace(position, first, `{"accountId":"p1","name":"One"}`, 1),
		strings.Replace(position, first, `{"accountId":"p1","name":"One","location":{"x":0,"y":0,"z":0}}`, 1),
		strings.Replace(position, `"name":`, `"health":0,"isDBNO":true,"name":`, 1),
		strings.Replace(position, `"name":`, `"health":0,"name":`, 1))
	tr := readReplay(t, input).Tracks["p1"]
	if len(tr) != 4 || !tr[0].Missing || !tr[1].Missing || !tr[2].Alive || tr[3].Alive {
		t.Fatal(tr)
	}
}

func TestReplayPreservesLegacyMatch(t *testing.T) {
	start := strings.Replace(matchOpen, `"mapName"`, `"characters":[`+second+`],"mapName"`, 1)
	warmup := strings.Replace(position, "2026-01-01T00:00:05Z", "2025-12-31T23:59:55Z", 1)
	input := "[" + warmup + "," + start + "," + matchClose + "]"
	original, err := Parse(strings.NewReader(input))
	if err != nil {
		t.Fatal(err)
	}
	r := readReplay(t, input)
	if !reflect.DeepEqual(original, r.Match) {
		t.Fatalf("want %+v, got %+v", original, r.Match)
	}
	if len(r.Players) != 2 || r.Players["p1"].Name != "One" || r.Players["p2"].Name != "Two" {
		t.Fatal(r.Players)
	}
	lim := defaultLimits
	lim.players = 1
	if _, err := parseReplayWithLimits(strings.NewReader(input), lim); err == nil {
		t.Fatal("player limit must include warm-up and roster")
	}
}

func TestZonePreservesPhaseContext(t *testing.T) {
	withContext := strings.Replace(zone, `"gameState":`, `"common":{"isGame":2.5},"phase":3,"gameState":`, 1)
	got := readReplay(t, array(withContext)).Zones[0]
	if got.Phase == nil || *got.Phase != 3 || got.IsGame == nil || *got.IsGame != 2.5 {
		t.Fatal(got)
	}
}
