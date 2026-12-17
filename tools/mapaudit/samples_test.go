package main

import (
	"errors"
	"strings"
	"testing"
	"testing/iotest"
	"time"
)

const (
	testMatchStart = `{"_T":"LogMatchStart","_D":"2026-01-01T00:00:00Z","mapName":"Baltic_Main"}`
	testMatchEnd   = `{"_T":"LogMatchEnd","_D":"2026-01-01T00:10:00Z"}`
	testPlayerA    = `{"accountId":"account.alpha","name":"AlphaPlayer"`
	testPlayerB    = `{"accountId":"account.bravo","name":"BravoPlayer"`
)

func wrapTelemetry(events ...string) string {
	return "[" + testMatchStart + "," + strings.Join(events, ",") + "," + testMatchEnd + "]"
}

func posEvent(at, player string, fields ...string) string {
	loc, extra := fields[0], fields[1:]
	ch := player
	if loc != "" {
		ch += `,"location":` + loc
	}
	if len(extra) > 0 {
		ch += "," + strings.Join(extra, ",")
	}
	ch += "}"
	return `{"_T":"LogPlayerPosition","_D":"` + at + `","character":` + ch + `}`
}

func readTestSamples(t *testing.T, input string) observations {
	t.Helper()
	got, err := readSamples(iotest.OneByteReader(strings.NewReader(input)))
	if err != nil {
		t.Fatalf("readSamples failed: %v", err)
	}
	return got
}

func assertSampleMatch(t *testing.T, got, want sample) {
	t.Helper()
	if got.kind != want.kind || got.at != want.at || got.point != want.point {
		t.Fatalf("got sample %+v, want kind=%q at=%v point=%v", got, want.kind, want.at, want.point)
	}
}

func assertDistinctAnonymousPlayers(t *testing.T, samples []sample) {
	t.Helper()
	if samples[0].player == "" || samples[1].player == "" || samples[0].player == samples[1].player {
		t.Fatalf("expected distinct non-empty player keys, got %q and %q", samples[0].player, samples[1].player)
	}
	for _, s := range samples {
		if strings.Contains(s.player, "account.") || strings.Contains(s.player, "Player") {
			t.Fatalf("account leaked in sample.player: %q", s.player)
		}
	}
}

func TestReadSamplesMetadataPrivacyAndSorting(t *testing.T) {
	input := wrapTelemetry(
		posEvent("2025-12-31T23:59:50Z", testPlayerA, `{"x":100,"y":200,"z":300}`),
		posEvent("2026-01-01T00:00:20Z", testPlayerB, `{"x":2000,"y":4000,"z":600}`),
		posEvent("2026-01-01T00:00:15Z", testPlayerA, `{"x":1000,"y":2000,"z":300}`),
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:10Z","character":`+testPlayerA+`}}`,
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:10Z","character":`+testPlayerB+`}}`,
	)
	got := readTestSamples(t, input)
	if got.name != "Baltic_Main" || got.periodic != 3 || len(got.samples) != 2 {
		t.Fatalf("unexpected observations: %+v", got)
	}
	assertSampleMatch(t, got.samples[0], sample{kind: kindPosition, at: 15 * time.Second, point: [3]float32{10, 3, 20}})
	assertSampleMatch(t, got.samples[1], sample{kind: kindPosition, at: 20 * time.Second, point: [3]float32{20, 6, 40}})
	assertDistinctAnonymousPlayers(t, got.samples)
}

func TestReadSamplesPositionFiltersAndLifecycle(t *testing.T) {
	p1 := testPlayerA
	swimChar := `{"accountId":"account.alpha"}`
	input := wrapTelemetry(
		// Warm-up swim must not poison the match after teleporting to plane.
		`{"_T":"LogSwimStart","_D":"2025-12-31T23:59:55Z","character":`+swimChar+`}`,
		// Out-of-order: post-landing position appears before landing event.
		posEvent("2026-01-01T00:00:30Z", p1, `{"x":100,"y":100,"z":100}`),
		posEvent("2026-01-01T00:00:05Z", p1, `{"x":100,"y":100,"z":100}`), // pre-landing
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:20Z","character":`+p1+`}}`,
		posEvent("2026-01-01T00:00:35Z", p1, `{"x":0,"y":0,"z":0}`), // zero
		posEvent("2026-01-01T00:00:36Z", p1, ""),                    // missing
		posEvent("2026-01-01T00:00:37Z", p1, `{"x":100,"y":100,"z":100}`, `"health":0`),
		posEvent("2026-01-01T00:00:38Z", p1, `{"x":100,"y":100,"z":100}`, `"isDBNO":true`),
		posEvent("2026-01-01T00:00:39Z", p1, `{"x":100,"y":100,"z":100}`, `"isInVehicle":true`),
		`{"_T":"LogPlayerAttack","_D":"2026-01-01T00:00:40Z","attacker":`+p1+`,"location":{"x":100,"y":100,"z":100}}}`,
		`{"_T":"LogSwimEnd","_D":"2026-01-01T00:01:00Z","character":`+swimChar+`}`, // out-of-order vs start, no name
		posEvent("2026-01-01T00:00:50Z", p1, `{"x":200,"y":200,"z":200}`),          // swimming
		`{"_T":"LogSwimStart","_D":"2026-01-01T00:00:45Z","character":`+swimChar+`}`,
		posEvent("2026-01-01T00:01:10Z", p1, `{"x":300,"y":300,"z":300}`),  // after swim
		posEvent("2026-01-01T00:01:11Z", p1, `{"x":1e41,"y":300,"z":300}`), // float32 overflow
		`{"_T":"LogPlayerKillV2","_D":"2026-01-01T00:01:20Z","victim":`+p1+`}}`,
		posEvent("2026-01-01T00:01:30Z", p1, `{"x":400,"y":400,"z":400}`), // dead despite omitted health
		`{"_T":"LogPlayerRedeploy","_D":"2026-01-01T00:01:40Z","character":`+p1+`}}`,
		posEvent("2026-01-01T00:01:50Z", p1, `{"x":500,"y":500,"z":500}`), // respawned, not landed
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:02:00Z","character":`+p1+`}}`,
		posEvent("2026-01-01T00:02:10Z", p1, `{"x":600,"y":600,"z":600}`), // landed after respawn
		`{"_T":"LogPlayerKill","_D":"2026-01-01T00:03:00Z","victim":`+p1+`}}`,
		`{"_T":"LogPlayerRespawn","_D":"2026-01-01T00:03:10Z","character":`+p1+`}}`,
		posEvent("2026-01-01T00:03:20Z", p1, `{"x":650,"y":650,"z":650}`), // respawned, not landed
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:03:30Z","character":`+p1+`}}`,
		posEvent("2026-01-01T00:10:00Z", p1, `{"x":700,"y":700,"z":700}`), // exact match end
		posEvent("2026-01-01T00:10:01Z", p1, `{"x":700,"y":700,"z":700}`), // post-match
	)
	got := readTestSamples(t, input)
	if got.periodic != 16 {
		t.Fatalf("want periodic=16, got %d", got.periodic)
	}
	wantTimes := []time.Duration{30 * time.Second, 70 * time.Second, 130 * time.Second, 10 * time.Minute}
	if len(got.samples) != len(wantTimes) {
		t.Fatalf("want %d samples, got %+v", len(wantTimes), got.samples)
	}
	for i, want := range wantTimes {
		if got.samples[i].at != want || got.samples[i].kind != kindPosition {
			t.Fatalf("sample[%d] = %+v, want at=%v", i, got.samples[i], want)
		}
	}
}

func TestReadSamplesInteractionAndDoorDestroy(t *testing.T) {
	input := wrapTelemetry(
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:01Z","character":`+testPlayerA+`}}`,
		`{"_T":"LogObjectInteraction","_D":"2025-12-31T23:59:59Z","character":`+testPlayerA+`,"location":{"x":500,"y":600,"z":100}},"objectType":"Door"}`,
		`{"_T":"LogObjectInteraction","_D":"2026-01-01T00:00:05Z","character":`+testPlayerA+`,"location":{"x":500,"y":600,"z":100}},"objectType":"Door","objectTypeStatus":"Opening"}`,
		`{"_T":"LogObjectInteraction","_D":"2026-01-01T00:00:06Z","character":`+testPlayerA+`,"location":{"x":0,"y":0,"z":0}},"objectType":"Door"}`,
		`{"_T":"LogObjectInteraction","_D":"2026-01-01T00:00:07Z","character":`+testPlayerA+`,"location":{"x":500,"y":600,"z":100}},"objectType":"VendingMachine"}`,
		`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:00:08Z","character":`+testPlayerA+`,"location":{"x":999,"y":999,"z":999}},"objectType":"Door","objectLocation":{"x":1200,"y":1300,"z":200}}`,
		`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:00:09Z","character":`+testPlayerA+`,"location":{"x":999,"y":999,"z":999}},"objectType":"Door","objectLocation":{"x":0,"y":0,"z":0}}`,
		`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:00:10Z","character":`+testPlayerA+`,"location":{"x":999,"y":999,"z":999}},"objectType":"Door"}`,
		`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:00:11Z","objectType":"Fence","objectLocation":{"x":100,"y":100,"z":100}}`,
		`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:10:05Z","objectType":"Door","objectLocation":{"x":100,"y":100,"z":100}}`,
		`{"_T":"LogFutureEvent","character":{"location":1},"objectLocation":"ignored"}`,
	)
	got := readTestSamples(t, input)
	if got.periodic != 0 || len(got.samples) != 2 {
		t.Fatalf("want periodic=0 and 2 samples, got %+v", got)
	}
	assertSampleMatch(t, got.samples[0], sample{kind: kindInteraction, at: 5 * time.Second, point: [3]float32{5, 1, 6}})
	assertSampleMatch(t, got.samples[1], sample{kind: kindDoor, at: 8 * time.Second, point: [3]float32{12, 2, 13}})
	if got.samples[0].player == "" || got.samples[1].player != got.samples[0].player {
		t.Fatalf("unexpected player keys: interaction=%q door=%q", got.samples[0].player, got.samples[1].player)
	}
}

func TestReadDoorWithAndWithoutActor(t *testing.T) {
	input := wrapTelemetry(
		`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:00:08Z","character":`+testPlayerA+`,"type":"user"},"objectType":"Door","objectLocation":{"x":100,"y":200,"z":300}}`,
		`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:00:09Z","objectType":"Door","objectLocation":{"x":100,"y":200,"z":300}}`,
	)
	got := readTestSamples(t, input)
	if len(got.samples) != 2 || got.samples[0].actorType != "user" || got.samples[1].player != "" {
		t.Fatalf("unexpected actor attribution: %+v", got.samples)
	}
	if !strings.HasPrefix(got.samples[0].player, "#") {
		t.Fatal("door actor was not anonymized")
	}
}

func TestReadSamplesStability(t *testing.T) {
	a := posEvent("2026-01-01T00:00:20Z", testPlayerA, `{"x":100,"y":200,"z":300}`)
	b := posEvent("2026-01-01T00:00:20Z", testPlayerB, `{"x":400,"y":500,"z":600}`)
	input := wrapTelemetry(
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:10Z","character":`+testPlayerA+`}}`,
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:10Z","character":`+testPlayerB+`}}`,
		a, b,
	)
	first := readTestSamples(t, input)
	for i := 0; i < 10; i++ {
		again := readTestSamples(t, input)
		if len(again.samples) != len(first.samples) {
			t.Fatalf("run %d length mismatch", i)
		}
		for j := range first.samples {
			if again.samples[j] != first.samples[j] {
				t.Fatalf("run %d unstable at %d: %+v vs %+v", i, j, again.samples[j], first.samples[j])
			}
		}
	}
}

func TestReadSamplesRejectsInvalidInputs(t *testing.T) {
	if _, err := readSamples(nil); err == nil {
		t.Fatal("expected error for nil reader")
	}
	broken := errors.New("read failed")
	if _, err := readSamples(iotest.ErrReader(broken)); !errors.Is(err, broken) {
		t.Fatalf("want broken error, got %v", err)
	}
	badCases := []string{
		"{}",
		`[{"_T":"LogMatchStart","_D":"2026-01-01T00:00:00Z","mapName":"Baltic_Main"}]`,
		wrapTelemetry(`{"_T":"LogSwimStart","_D":"bad","character":` + testPlayerA + `}}`),
		wrapTelemetry(`{"_T":"LogSwimEnd","_D":"2026-01-01T00:00:05Z","character":{"accountId":""}}`),
		wrapTelemetry(`{"_T":"LogObjectDestroy","_D":"bad","objectType":"Door","objectLocation":{"x":1,"y":2,"z":3}}`),
		wrapTelemetry(`{"_T":"LogObjectDestroy","_D":"2026-01-01T00:00:05Z","objectType":"Door","objectLocation":{"x":1,"y":2}}`),
	}
	for _, tc := range badCases {
		if _, err := readSamples(strings.NewReader(tc)); err == nil {
			t.Errorf("expected error for input %s", tc)
		}
	}
}

func TestReadSamplesDistinguishesAIWithoutEchoingUnknownTypes(t *testing.T) {
	got := readTestSamples(t, wrapTelemetry(
		`{"_T":"LogParachuteLanding","_D":"2026-01-01T00:00:01Z","character":`+testPlayerA+`}}`,
		posEvent("2026-01-01T00:00:10Z", testPlayerA, `{"x":100,"y":200,"z":300}`, `"type":"user_ai"`),
		`{"_T":"LogObjectInteraction","_D":"2026-01-01T00:00:16Z","character":`+testPlayerB+`,"type":"private","location":{"x":500,"y":600,"z":100}},"objectType":"Door"}`,
	))
	if len(got.samples) != 2 || got.samples[0].actorType != "user_ai" || got.samples[1].actorType != "" {
		t.Fatalf("unexpected classifications: %+v", got)
	}
}
