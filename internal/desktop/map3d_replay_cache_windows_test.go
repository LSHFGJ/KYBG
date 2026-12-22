//go:build windows

package desktop

import (
	"os"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

func TestReplayDiskCacheRoundtripAndInvalidation(t *testing.T) {
	cacheRoot := t.TempDir()
	meta := replaySourceMeta{key: "file|/tmp/match.json", size: 1234, modTimeNano: 56789}
	start := time.Date(2026, 1, 2, 3, 4, 5, 0, time.UTC)
	phase := 2
	isGame := 1.5
	want := pubgtelemetry.Replay{
		Match: pubgtelemetry.Match{
			ID:      "m-1",
			Map:     "Baltic_Main",
			Start:   start,
			End:     start.Add(20 * time.Minute),
			Players: []pubgtelemetry.Player{{ID: "p1", Name: "One"}},
		},
		Teams:   map[string]int{"p1": 1},
		Players: map[string]pubgtelemetry.Player{"p1": {ID: "p1", Name: "One"}},
		Tracks: map[string][]pubgtelemetry.Position{
			"p1": {{At: start, Location: pubgtelemetry.Location{X: 100, Y: 200, Z: 30}, Alive: true}},
		},
		Zones: []pubgtelemetry.ZoneSnapshot{
			{At: start, Phase: &phase, IsGame: &isGame, SafetyZone: &pubgtelemetry.Circle{Center: pubgtelemetry.Location{X: 1, Y: 2, Z: 3}, Radius: 50}},
		},
	}

	saveReplayDiskCache(cacheRoot, meta, want)
	got, ok := loadReplayDiskCache(cacheRoot, meta)
	if !ok {
		t.Fatal("expected disk cache hit")
	}
	if got.Match.ID != want.Match.ID || len(got.Tracks["p1"]) != 1 || got.Zones[0].Phase == nil || *got.Zones[0].Phase != 2 {
		t.Fatalf("unexpected cached replay: %+v", got)
	}
	if _, ok := loadReplayDiskCache(cacheRoot, replaySourceMeta{key: meta.key, size: 1235, modTimeNano: meta.modTimeNano}); ok {
		t.Fatal("expected cache miss on size mismatch")
	}
	if _, ok := loadReplayDiskCache(cacheRoot, replaySourceMeta{key: meta.key, size: meta.size, modTimeNano: 99999}); ok {
		t.Fatal("expected cache miss on mtime mismatch")
	}
	path := replayDiskPath(cacheRoot, meta.key)
	if err := os.WriteFile(path, []byte("BADMAGIC"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, ok := loadReplayDiskCache(cacheRoot, meta); ok {
		t.Fatal("expected cache miss on invalid magic header")
	}
}

func TestReplayLRUEvictionAndClone(t *testing.T) {
	var cache replayLRU
	for i := range replayLRUCapacity + 1 {
		key := replayLRUKey{sourceKey: "k" + string(rune('0'+i)), preferredPlayer: "p1"}
		cache.put(key, &map3dLoadedReplay{recordingID: "rec-" + string(rune('0'+i)), playerID: "p1"})
	}
	if cache.get(replayLRUKey{sourceKey: "k0", preferredPlayer: "p1"}) != nil {
		t.Fatal("expected oldest entry k0 to be evicted")
	}
	hit := cache.get(replayLRUKey{sourceKey: "k1", preferredPlayer: "p1"})
	if hit == nil {
		t.Fatal("expected k1 cache hit")
	}
	cloned := cloneLoadedReplay("rec-other", hit)
	if cloned.recordingID != "rec-other" || hit.recordingID != "rec-1" {
		t.Fatalf("clone isolation failed: cloned=%q orig=%q", cloned.recordingID, hit.recordingID)
	}
}
