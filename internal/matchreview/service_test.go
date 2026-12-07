package matchreview

import (
	"context"
	"encoding/binary"
	"errors"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

const fixtureTelemetry = `[
  {"_T":"LogMatchDefinition","MatchId":"abc","_D":"2026-06-02T10:00:00Z"},
  {"_T":"LogMatchStart","mapName":"Baltic_Main","_D":"2026-06-02T10:00:10Z"},
  {"_T":"LogParachuteLanding","_D":"2026-06-02T10:00:20Z","character":{"name":"Tester","accountId":"account.test"}},
  {"_T":"LogPlayerMakeGroggy","_D":"2026-06-02T10:00:30Z","attacker":{"name":"Tester","accountId":"account.test"},"victim":{"name":"Opponent","accountId":"account.other"}},
  {"_T":"LogPlayerKillV2","_D":"2026-06-02T10:00:32Z","finisher":{"name":"Tester","accountId":"account.test"},"killer":{"name":"Other","accountId":"account.third"},"victim":{"name":"Opponent","accountId":"account.other"}},
  {"_T":"LogPlayerKillV2","_D":"2026-06-02T10:00:54Z","killer":{"name":"Opponent","accountId":"account.other"},"victim":{"name":"Tester","accountId":"account.test"}},
  {"_T":"LogMatchEnd","_D":"2026-06-02T10:04:10Z"}
]`

func TestReviewRoundTrip(t *testing.T) {
	svc, recording := fixtureRecording(t, "Baltic_Main")
	if _, err := svc.Load(recording.ID); !errors.Is(err, ErrNotImported) {
		t.Fatalf("empty review: %v", err)
	}
	source := fixtureSource(t)
	imported, err := svc.Import(context.Background(), recording.ID, source)
	if err != nil || len(imported.Events) != 5 {
		t.Fatalf("imported events = %+v, err = %v", imported.Events, err)
	}
	if _, err := svc.Position(recording.ID, "start"); !errors.Is(err, ErrPosition) {
		t.Fatalf("unaligned position: %v", err)
	}
	anchors := [2]Anchor{{EventID: "1", Position: 20 * time.Second}, {EventID: "2", Position: 30 * time.Second}}
	if _, err := svc.Align(recording.ID, anchors); err != nil {
		t.Fatal(err)
	}
	reopened := New(svc.root)
	for _, want := range []seekExpectation{
		{eventID: "start", path: recording.Path, at: 10 * time.Second},
		{eventID: "3", path: recording.Path, at: 32 * time.Second},
	} {
		expectSeek(t, reopened, seekFixture{recording: recording.ID, want: want})
	}
	review, err := reopened.Load(recording.ID)
	if err != nil {
		t.Fatal(err)
	}
	if review.Events[3].Label != "Finished Opponent" || review.Events[4].Seekable {
		t.Fatalf("unexpected resolved events: %+v", review.Events)
	}
}

type seekFixture struct {
	recording string
	want      seekExpectation
}

type seekExpectation struct {
	eventID string
	path    string
	at      time.Duration
}

func expectSeek(t *testing.T, service *Service, target seekFixture) {
	t.Helper()
	seek, err := service.Position(target.recording, target.want.eventID)
	if err != nil || seek.Path != target.want.path || seek.Position != target.want.at {
		t.Fatalf("%s: expected %v, got %+v (%v)", target.want.eventID, target.want.at, seek, err)
	}
}

func TestReviewRejectsBadMatchesAndAnchors(t *testing.T) {
	svc, recording := fixtureRecording(t, "Desert_Main")
	source := fixtureSource(t)
	if _, err := svc.Import(context.Background(), recording.ID, source); !errors.Is(err, ErrMatch) {
		t.Fatalf("unrelated map: %v", err)
	}
	svc, recording = fixtureRecording(t, "Baltic_Main")
	other := source
	other.Player = "Missing"
	if _, err := svc.Import(context.Background(), recording.ID, other); !errors.Is(err, ErrPlayer) {
		t.Fatalf("unknown player: %v", err)
	}
	if _, err := svc.Import(context.Background(), recording.ID, source); err != nil {
		t.Fatal(err)
	}
	mismatch := [2]Anchor{{EventID: "1", Position: 20 * time.Second}, {EventID: "2", Position: 34 * time.Second}}
	if _, err := svc.Align(recording.ID, mismatch); !errors.Is(err, ErrAnchor) {
		t.Fatalf("mismatched event pair: %v", err)
	}
	if _, err := svc.Position(recording.ID, "start"); !errors.Is(err, ErrPosition) {
		t.Fatalf("bad alignment enabled playback: %v", err)
	}
}

func fixtureRecording(t *testing.T, mapName string) (*Service, recordinglibrary.Recording) {
	t.Helper()
	root := t.TempDir()
	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: root})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = lib.Close() })
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	stage, err := lib.Allocate(start)
	if err != nil {
		t.Fatal(err)
	}
	media := make([]byte, 116)
	binary.BigEndian.PutUint32(media, uint32(len(media)))
	copy(media[4:], "moov")
	binary.BigEndian.PutUint32(media[8:], 108)
	copy(media[12:], "mvhd")
	binary.BigEndian.PutUint32(media[28:], 1000)
	binary.BigEndian.PutUint32(media[32:], 45_000)
	if err := os.WriteFile(stage, media, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := lib.Publish(stage, recordinglibrary.Info{Start: start, Match: true, Map: mapName}); err != nil {
		t.Fatal(err)
	}
	items, err := lib.Recordings()
	if err != nil || len(items) != 1 {
		t.Fatalf("expected one match, got %v (%v)", items, err)
	}
	return New(root), items[0]
}

func fixtureSource(t *testing.T) ImportSource {
	t.Helper()
	path := filepath.Join(t.TempDir(), "telemetry.json")
	if err := os.WriteFile(path, []byte(fixtureTelemetry), 0o600); err != nil {
		t.Fatal(err)
	}
	return ImportSource{Path: path, Player: "Tester"}
}
