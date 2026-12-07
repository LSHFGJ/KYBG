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

const (
	testMatchUUID   = "02345678-1234-4567-8123-456789abcdef"
	testUpperUUID   = "02345678-1234-4567-8123-456789ABCDEF"
	testOtherUUID   = "12345678-1234-4567-8123-456789abcdef"
	testTelemetryID = `[
  {"_T":"LogMatchDefinition","MatchId":"match.bro.airoyale.pc-2018-44.steam.squad.as.2026.06.02.10.` + testMatchUUID + `","_D":"2026-06-02T10:00:00Z"},
  {"_T":"LogMatchStart","mapName":"Baltic_Main","_D":"2026-06-02T10:00:10Z"},
  {"_T":"LogParachuteLanding","_D":"2026-06-02T10:00:20Z","character":{"name":"Tester","accountId":"account.test"}},
  {"_T":"LogPlayerMakeGroggy","_D":"2026-06-02T10:00:30Z","attacker":{"name":"Tester","accountId":"account.test"},"victim":{"name":"Opponent","accountId":"account.other"}},
  {"_T":"LogPlayerKillV2","_D":"2026-06-02T10:00:32Z","finisher":{"name":"Tester","accountId":"account.test"},"killer":{"name":"Other","accountId":"account.third"},"victim":{"name":"Opponent","accountId":"account.other"}},
  {"_T":"LogPlayerKillV2","_D":"2026-06-02T10:00:54Z","killer":{"name":"Opponent","accountId":"account.other"},"victim":{"name":"Tester","accountId":"account.test"}},
  {"_T":"LogMatchEnd","_D":"2026-06-02T10:04:10Z"}
]`
)

func TestAutoAlignmentRoundTripAndManualOverride(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
		Start:               start,
		FrameOriginUnixNano: start.Add(2 * time.Second).UnixNano(),
		Match:               true,
		MatchID:             testMatchUUID,
		Map:                 "Baltic_Main",
		Mode:                "squad",
	}, 45*time.Second)

	imported, err := svc.Import(context.Background(), rec.ID, writeTelemetryFile(t, testTelemetryID))
	if err != nil {
		t.Fatalf("Import() error = %v", err)
	}
	assertAutoImportResult(t, imported)
	assertAutoSeekPositions(t, New(svc.root), rec)

	// Manual two-anchor calibration must override automatic timing.
	anchors := [2]Anchor{
		{EventID: "1", Position: 19 * time.Second},
		{EventID: "2", Position: 29 * time.Second},
	}
	overridden, err := svc.Align(rec.ID, anchors)
	if err != nil || overridden.Automatic || len(overridden.Anchors) != 2 {
		t.Fatalf("Align() override = %+v, %v", overridden, err)
	}
	expectSeek(t, New(svc.root), seekFixture{
		recording: rec.ID,
		want:      seekExpectation{eventID: "start", path: rec.Path, at: 9 * time.Second},
	})
}

func assertAutoImportResult(t *testing.T, imported Review) {
	t.Helper()
	if !imported.Automatic || len(imported.Anchors) != 0 || imported.MatchID != testMatchUUID {
		t.Fatalf("unexpected auto imported review: %+v", imported)
	}
	if !imported.Events[0].Seekable || imported.Events[0].VideoTime != 8*time.Second {
		t.Fatalf("start event = %+v, want seekable at 8s", imported.Events[0])
	}
	if imported.Events[4].Seekable {
		t.Fatalf("out-of-bounds event was seekable: %+v", imported.Events[4])
	}
}

func assertAutoSeekPositions(t *testing.T, svc *Service, rec recordinglibrary.Recording) {
	t.Helper()
	loaded, err := svc.Load(rec.ID)
	if err != nil || !loaded.Automatic {
		t.Fatalf("Load() = %+v, %v", loaded, err)
	}
	for _, tc := range []seekExpectation{
		{eventID: "start", path: rec.Path, at: 8 * time.Second},
		{eventID: "1", path: rec.Path, at: 18 * time.Second},
		{eventID: "3", path: rec.Path, at: 30 * time.Second},
	} {
		expectSeek(t, svc, seekFixture{recording: rec.ID, want: tc})
	}
	if _, err := svc.Position(rec.ID, "4"); !errors.Is(err, ErrPosition) {
		t.Fatalf("out-of-bounds Position(4) = %v, want ErrPosition", err)
	}
}

func TestAutoAlignmentLegacyFallback(t *testing.T) {
	baseStart := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)

	t.Run("zero_origin_with_match_id", func(t *testing.T) {
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start: baseStart, Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
		}, 45*time.Second)
		assertManualFallback(t, svc, rec, writeTelemetryFile(t, testTelemetryID))
	})

	t.Run("missing_match_id_with_origin", func(t *testing.T) {
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start: baseStart, FrameOriginUnixNano: baseStart.Add(time.Second).UnixNano(),
			Match: true, Map: "Baltic_Main",
		}, 45*time.Second)
		assertManualFallback(t, svc, rec, writeTelemetryFile(t, testTelemetryID))
	})
}

func TestAutoAlignmentWrongAndCanonicalGUID(t *testing.T) {
	start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
	origin := start.Add(time.Second).UnixNano()

	for _, tc := range []struct {
		name      string
		recGUID   string
		telemetry ImportSource
	}{
		{"wrong_guid", testOtherUUID, writeTelemetryFile(t, testTelemetryID)},
		{"missing_telemetry_guid", testMatchUUID, fixtureSource(t)},
		{"non_canonical_recording_guid", "not-a-guid", writeTelemetryFile(t, testTelemetryID)},
	} {
		t.Run(tc.name, func(t *testing.T) {
			svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
				Start: start, FrameOriginUnixNano: origin,
				Match: true, MatchID: tc.recGUID, Map: "Baltic_Main",
			}, 45*time.Second)
			if _, err := svc.Import(context.Background(), rec.ID, tc.telemetry); !errors.Is(err, ErrMatch) {
				t.Fatalf("Import(%s) error = %v, want ErrMatch", tc.name, err)
			}
		})
	}

	t.Run("uppercase_canonical_recording_guid_accepted", func(t *testing.T) {
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start: start, FrameOriginUnixNano: origin,
			Match: true, MatchID: testUpperUUID, Map: "Baltic_Main",
		}, 45*time.Second)
		imported, err := svc.Import(context.Background(), rec.ID, writeTelemetryFile(t, testTelemetryID))
		if err != nil || !imported.Automatic || imported.MatchID != testMatchUUID {
			t.Fatalf("uppercase GUID import = %+v, %v", imported, err)
		}
	})
}

func TestAutoAlignmentOutOfRange(t *testing.T) {
	t.Run("match_starts_after_video_ends_rejected", func(t *testing.T) {
		start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start: start, FrameOriginUnixNano: start.UnixNano(),
			Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
		}, 8*time.Second)
		if _, err := svc.Import(context.Background(), rec.ID, writeTelemetryFile(t, testTelemetryID)); !errors.Is(err, ErrMatch) {
			t.Fatalf("after-video match error = %v, want ErrMatch", err)
		}
	})

	t.Run("match_after_origin_plus_duration_falls_back_to_manual", func(t *testing.T) {
		start := time.Date(2026, 6, 2, 10, 0, 0, 0, time.UTC)
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start: start, FrameOriginUnixNano: start.Add(-12 * time.Second).UnixNano(),
			Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
		}, 20*time.Second)
		assertUnalignedImport(t, svc, rec, writeTelemetryFile(t, testTelemetryID))
		if _, err := svc.Align(rec.ID, [2]Anchor{
			{EventID: "start", Position: 5 * time.Second},
			{EventID: "1", Position: 15 * time.Second},
		}); err != nil {
			t.Fatalf("manual Align() error = %v", err)
		}
		expectSeek(t, svc, seekFixture{
			recording: rec.ID,
			want:      seekExpectation{eventID: "start", path: rec.Path, at: 5 * time.Second},
		})
	})
}

func TestAutoAlignmentPartialRecordings(t *testing.T) {
	t.Run("legitimate_partial_after_match_start", func(t *testing.T) {
		start := time.Date(2026, 6, 2, 10, 0, 12, 0, time.UTC)
		origin := time.Date(2026, 6, 2, 10, 0, 13, 0, time.UTC).UnixNano()
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start: start, FrameOriginUnixNano: origin,
			Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
		}, 45*time.Second)
		imported, err := svc.Import(context.Background(), rec.ID, writeTelemetryFile(t, testTelemetryID))
		if err != nil || !imported.Automatic || imported.Events[0].Seekable {
			t.Fatalf("unexpected partial import = %+v, %v", imported, err)
		}
		if !imported.Events[1].Seekable || imported.Events[1].VideoTime != 7*time.Second {
			t.Fatalf("landing event = %+v, want seekable at 7s", imported.Events[1])
		}
		if _, err := svc.Position(rec.ID, "start"); !errors.Is(err, ErrPosition) {
			t.Fatalf("Position(start) = %v, want ErrPosition", err)
		}
		expectSeek(t, svc, seekFixture{
			recording: rec.ID,
			want:      seekExpectation{eventID: "1", path: rec.Path, at: 7 * time.Second},
		})
	})

	t.Run("partial_with_no_events_in_video_falls_back_to_manual", func(t *testing.T) {
		start := time.Date(2026, 6, 2, 10, 0, 12, 0, time.UTC)
		origin := time.Date(2026, 6, 2, 10, 0, 14, 0, time.UTC).UnixNano()
		svc, rec := publishSyntheticRecording(t, recordinglibrary.Info{
			Start: start, FrameOriginUnixNano: origin,
			Match: true, MatchID: testMatchUUID, Map: "Baltic_Main",
		}, 5*time.Second)
		assertUnalignedImport(t, svc, rec, writeTelemetryFile(t, testTelemetryID))
	})
}

func assertUnalignedImport(t *testing.T, svc *Service, rec recordinglibrary.Recording, source ImportSource) {
	t.Helper()
	imported, err := svc.Import(context.Background(), rec.ID, source)
	if err != nil {
		t.Fatalf("Import() error = %v", err)
	}
	if imported.Automatic {
		t.Fatalf("expected manual fallback, got automatic: %+v", imported)
	}
	for _, ev := range imported.Events {
		if ev.Seekable {
			t.Fatalf("unaligned event should not be seekable: %+v", ev)
		}
	}
	if _, err := svc.Position(rec.ID, "start"); !errors.Is(err, ErrPosition) {
		t.Fatalf("unaligned Position(start) = %v, want ErrPosition", err)
	}
}

func assertManualFallback(t *testing.T, svc *Service, rec recordinglibrary.Recording, source ImportSource) {
	t.Helper()
	assertUnalignedImport(t, svc, rec, source)
	anchors := [2]Anchor{{EventID: "1", Position: 20 * time.Second}, {EventID: "2", Position: 30 * time.Second}}
	if _, err := svc.Align(rec.ID, anchors); err != nil {
		t.Fatalf("manual Align() error = %v", err)
	}
	expectSeek(t, svc, seekFixture{
		recording: rec.ID,
		want:      seekExpectation{eventID: "start", path: rec.Path, at: 10 * time.Second},
	})
}

func publishSyntheticRecording(t *testing.T, info recordinglibrary.Info, duration time.Duration) (*Service, recordinglibrary.Recording) {
	t.Helper()
	root := t.TempDir()
	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: root})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = lib.Close() })
	stage, err := lib.Allocate(info.Start)
	if err != nil {
		t.Fatal(err)
	}
	media := make([]byte, 116)
	binary.BigEndian.PutUint32(media, uint32(len(media)))
	copy(media[4:], "moov")
	binary.BigEndian.PutUint32(media[8:], 108)
	copy(media[12:], "mvhd")
	binary.BigEndian.PutUint32(media[28:], 1000)
	binary.BigEndian.PutUint32(media[32:], uint32(duration.Milliseconds()))
	if err := os.WriteFile(stage, media, 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := lib.Publish(stage, info); err != nil {
		t.Fatal(err)
	}
	items, err := lib.Recordings()
	if err != nil || len(items) != 1 {
		t.Fatalf("expected one recording, got %+v (%v)", items, err)
	}
	return New(root), items[0]
}

func writeTelemetryFile(t *testing.T, body string) ImportSource {
	t.Helper()
	path := filepath.Join(t.TempDir(), "telemetry.json")
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	return ImportSource{Path: path, Player: "Tester"}
}
