package pubgtelemetry

import (
	"reflect"
	"strings"
	"testing"
)

func TestReplayTeams(t *testing.T) {
	input := `[{"_T":"LogMatchStart","_D":"2026-01-01T00:00:00Z","mapName":"Baltic_Main","characters":[{"accountId":"p1","name":"One","teamId":3},{"character":{"accountId":"p2","name":"Two","teamId":3}},{"accountId":"zero","name":"Zero","teamId":0},{"accountId":"neg","name":"Negative","teamId":-2}]},` +
		`{"_T":"LogPlayerPosition","_D":"2026-01-01T00:00:05Z","character":{"accountId":"p3","name":"Three","teamId":7}},` +
		`{"_T":"LogPlayerPosition","_D":"2026-01-01T00:00:06Z","character":{"accountId":"p1","name":"One","teamId":0}},` + matchClose + `]`
	got := readReplay(t, input)
	if want := map[string]int{"p1": 3, "p2": 3, "p3": 7}; !reflect.DeepEqual(want, got.Teams) {
		t.Fatalf("want %v, got %v", want, got.Teams)
	}
	if _, err := Parse(strings.NewReader(input)); err != nil {
		t.Fatal(err)
	}
}
