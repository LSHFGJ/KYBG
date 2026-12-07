package autorecord

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

type publishedMatchSpec struct {
	payload  string
	key      string
	mode     string
	mapName  string
	wantUUID string
}

func pushCompletedMatch(t *testing.T, h *fakeHarness, workerNum int, spec publishedMatchSpec) {
	t.Helper()
	h.waitForWorkers(t, workerNum)
	h.pushEvents(
		matchsignal.Event{Kind: matchsignal.Started, Key: spec.key, Mode: spec.mode, Map: spec.mapName},
		matchsignal.Event{Kind: matchsignal.Ended, Key: spec.key, Mode: spec.mode, Map: spec.mapName},
	)
	h.waitForSaved(t, 1)
}

func openPublishedRecordings(t *testing.T, root string, wantCount int) []recordinglibrary.Recording {
	t.Helper()
	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: root})
	if err != nil {
		t.Fatalf("recordinglibrary.Open() error = %v", err)
	}
	defer func() { _ = lib.Close() }()

	recs, err := lib.Recordings()
	if err != nil {
		t.Fatalf("Recordings() error = %v", err)
	}
	if len(recs) != wantCount {
		t.Fatalf("expected %d recordings, got %d (%+v)", wantCount, len(recs), recs)
	}
	return recs
}

func readRecordFile(t *testing.T, root, id string) string {
	t.Helper()
	path := filepath.Join(root, ".kybg", "records", id+".json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("ReadFile(%s) error = %v", path, err)
	}
	return string(raw)
}

func indexPublishedRecordings(t *testing.T, recs []recordinglibrary.Recording) map[string]recordinglibrary.Recording {
	t.Helper()
	byMap := make(map[string]recordinglibrary.Recording, len(recs))
	var sessions []recordinglibrary.Recording
	for _, rec := range recs {
		if rec.Match {
			byMap[rec.Map] = rec
			continue
		}
		sessions = append(sessions, rec)
	}
	if len(sessions) != 1 || sessions[0].MatchID != "" {
		t.Fatalf("unexpected session recordings: %+v", sessions)
	}
	return byMap
}

func assertPublishedSpec(t *testing.T, root string, byMap map[string]recordinglibrary.Recording, spec publishedMatchSpec) {
	t.Helper()
	rec, ok := byMap[spec.mapName]
	if !ok || rec.MatchID != spec.wantUUID {
		t.Fatalf("map %q recording = %+v (found=%v), want MatchID=%q", spec.mapName, rec, ok, spec.wantUUID)
	}
	raw := readRecordFile(t, root, rec.ID)
	if strings.Contains(raw, "__USER__") {
		t.Fatalf("record JSON must not contain user suffix: %s", raw)
	}
	if spec.wantUUID == "" && strings.Contains(raw, `"matchId"`) {
		t.Fatalf("record JSON should omit matchId: %s", raw)
	}
	if spec.wantUUID != "" && !strings.Contains(raw, `"matchId":"`+spec.wantUUID+`"`) {
		t.Fatalf("record JSON missing matchId: %s", raw)
	}
}

func assertPublishedSpecs(t *testing.T, root string, recs []recordinglibrary.Recording, specs []publishedMatchSpec) {
	t.Helper()
	byMap := indexPublishedRecordings(t, recs)
	for _, spec := range specs {
		assertPublishedSpec(t, root, byMap, spec)
	}
}

func TestControllerPublishesSteamMatchIDsAndIgnoresInvalid(t *testing.T) {
	const aiUUID = "1ad97f85-cf9b-11e7-b84e-0a586460f004"
	const legacyUUID = "2ad97f85-cf9b-11e7-b84e-0a586460f005"

	specs := []publishedMatchSpec{
		{payload: "ai-royale", key: "match.bro.airoyale.pc-2018-44.steam.squad.as.2026.12.06.08." + strings.ToUpper(aiUUID) + "__USER__opaque-user-1", mode: "squad", mapName: "Erangel", wantUUID: aiUUID},
		{payload: "legacy", key: "match.bro.official.pc-2018-44.steam.solo.na.2026.12.06.09." + legacyUUID, mode: "solo", mapName: "Miramar", wantUUID: legacyUUID},
		{payload: "kakao", key: "match.bro.official.pc-2018-44.kakao.squad.as.2026.12.06.10.3ad97f85-cf9b-11e7-b84e-0a586460f006", mode: "squad", mapName: "Taego"},
		{payload: "synthetic", key: "synthetic-dir", mode: "duo", mapName: "Sanhok"},
	}

	h := newHarness(t)
	h.setTarget(true)
	for _, spec := range specs {
		h.queueWorker(spec.payload, nil)
	}
	h.queueWorker("session-video", nil)

	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()

	for i, spec := range specs {
		pushCompletedMatch(t, h, i+1, spec)
	}
	h.waitForWorkers(t, len(specs)+1)
	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}

	recs := openPublishedRecordings(t, h.root, len(specs)+1)
	assertPublishedSpecs(t, h.root, recs, specs)
}

func TestControllerPreservesMatchIDAcrossWindowHideRestore(t *testing.T) {
	h := newHarness(t)
	target := gamewindow.Target{HWND: 1001, PID: 4242}
	h.setTargetState(target, true, false)
	h.queueWorker("part-1", nil)
	h.queueWorker("part-2", nil)

	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan error, 1)
	go func() {
		done <- runController(ctx, Config{RecorderPath: "rec.exe", RecordingDir: h.root, DemosDir: "demos"}, h.deps(time.Second))
	}()

	const wantUUID = "4ad97f85-cf9b-11e7-b84e-0a586460f007"
	key := "match.bro.airoyale.pc-2018-44.steam.squad.as.2026.12.06.08." + wantUUID + "__USER__opaque"

	h.waitForWorkers(t, 1)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Started, Key: key, Mode: "squad", Map: "Erangel"})
	time.Sleep(30 * time.Millisecond)

	// HWND change on the same PID triggers stopAndFinalize + reopenTargetIfReady with c.ongoing.
	h.setTargetState(gamewindow.Target{HWND: 2002, PID: target.PID}, true, false)
	h.waitForSaved(t, 1)
	h.waitForWorkers(t, 2)
	h.pushEvents(matchsignal.Event{Kind: matchsignal.Ended, Key: key, Mode: "squad", Map: "Erangel"})
	h.waitForSaved(t, 1)

	cancel()
	if err := <-done; err != nil {
		t.Fatalf("runController() error = %v", err)
	}

	recs := openPublishedRecordings(t, h.root, 2)
	for i, rec := range recs {
		if !rec.Match || rec.MatchID != wantUUID {
			t.Fatalf("recording[%d] = %+v, want Match=true and MatchID=%q", i, rec, wantUUID)
		}
	}
}
