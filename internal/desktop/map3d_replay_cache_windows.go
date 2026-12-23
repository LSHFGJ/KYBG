//go:build windows

package desktop

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/gob"
	"encoding/hex"
	"os"
	"path/filepath"
	"strconv"
	"sync"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

const (
	replayLRUCapacity = 4
	replayCacheMagic  = "KYBGRC01"
	replayCacheSubdir = "KYBG/replay-cache/v1"
)

type replaySourceMeta struct {
	key         string
	size        int64
	modTimeNano int64
}

type replayLRUKey struct {
	sourceKey       string
	preferredPlayer string
}

type replayLRUEntry struct {
	key    replayLRUKey
	loaded *map3dLoadedReplay
}

type replayLRU struct {
	mu      sync.Mutex
	entries []replayLRUEntry
}

var globalReplayLRU replayLRU

func (c *replayLRU) get(key replayLRUKey) *map3dLoadedReplay {
	if key.sourceKey == "" {
		return nil
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	for i, entry := range c.entries {
		if entry.key != key {
			continue
		}
		if i < len(c.entries)-1 {
			copy(c.entries[i:], c.entries[i+1:])
			c.entries[len(c.entries)-1] = entry
		}
		return entry.loaded
	}
	return nil
}

func (c *replayLRU) put(key replayLRUKey, loaded *map3dLoadedReplay) {
	if key.sourceKey == "" || loaded == nil {
		return
	}
	c.mu.Lock()
	defer c.mu.Unlock()
	for i, entry := range c.entries {
		if entry.key == key {
			c.entries[i].loaded = loaded
			if i < len(c.entries)-1 {
				updated := c.entries[i]
				copy(c.entries[i:], c.entries[i+1:])
				c.entries[len(c.entries)-1] = updated
			}
			return
		}
	}
	if len(c.entries) >= replayLRUCapacity {
		copy(c.entries, c.entries[1:])
		c.entries[len(c.entries)-1] = replayLRUEntry{key: key, loaded: loaded}
		return
	}
	c.entries = append(c.entries, replayLRUEntry{key: key, loaded: loaded})
}

func cloneLoadedReplay(id string, src *map3dLoadedReplay) *map3dLoadedReplay {
	if src == nil {
		return nil
	}
	cp := *src
	cp.recordingID = id
	return &cp
}

func localReplayMeta(path string) (replaySourceMeta, bool) {
	abs, err := filepath.Abs(path)
	if err != nil {
		return replaySourceMeta{}, false
	}
	info, err := os.Stat(abs)
	if err != nil || !info.Mode().IsRegular() {
		return replaySourceMeta{}, false
	}
	return replaySourceMeta{
		key:         "file|" + abs,
		size:        info.Size(),
		modTimeNano: info.ModTime().UnixNano(),
	}, true
}

func matchReplayMeta(matchID string) replaySourceMeta {
	return replaySourceMeta{key: "match|" + matchID}
}

func replayLRUKeyFor(meta replaySourceMeta, preferredPlayer string) replayLRUKey {
	if meta.key == "" {
		return replayLRUKey{}
	}
	sourceKey := meta.key + "|" + strconv.FormatInt(meta.size, 10) + "|" + strconv.FormatInt(meta.modTimeNano, 10)
	return replayLRUKey{sourceKey: sourceKey, preferredPlayer: preferredPlayer}
}

type replayDiskEntry struct {
	Size        int64
	ModTimeNano int64
	Replay      pubgtelemetry.Replay
}

func replayDiskPath(cacheRoot, sourceKey string) string {
	sum := sha256.Sum256([]byte(sourceKey))
	return filepath.Join(cacheRoot, filepath.FromSlash(replayCacheSubdir), hex.EncodeToString(sum[:])+".gob")
}

func loadReplayDiskCache(cacheRoot string, meta replaySourceMeta) (pubgtelemetry.Replay, bool) {
	if cacheRoot == "" || meta.key == "" {
		return pubgtelemetry.Replay{}, false
	}
	f, err := os.Open(replayDiskPath(cacheRoot, meta.key))
	if err != nil {
		return pubgtelemetry.Replay{}, false
	}
	defer func() { _ = f.Close() }()
	var magic [len(replayCacheMagic)]byte
	if _, err := f.Read(magic[:]); err != nil || !bytes.Equal(magic[:], []byte(replayCacheMagic)) {
		return pubgtelemetry.Replay{}, false
	}
	var entry replayDiskEntry
	if err := gob.NewDecoder(f).Decode(&entry); err != nil {
		return pubgtelemetry.Replay{}, false
	}
	if entry.Size != meta.size || entry.ModTimeNano != meta.modTimeNano {
		return pubgtelemetry.Replay{}, false
	}
	return entry.Replay, true
}

func saveReplayDiskCache(cacheRoot string, meta replaySourceMeta, replay pubgtelemetry.Replay) {
	if cacheRoot == "" || meta.key == "" {
		return
	}
	target := replayDiskPath(cacheRoot, meta.key)
	dir := filepath.Dir(target)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return
	}
	var buf bytes.Buffer
	buf.WriteString(replayCacheMagic)
	entry := replayDiskEntry{Size: meta.size, ModTimeNano: meta.modTimeNano, Replay: replay}
	if err := gob.NewEncoder(&buf).Encode(entry); err != nil {
		return
	}
	_ = writeReplayCacheAtomic(dir, target, buf.Bytes())
}

func writeReplayCacheAtomic(dir, target string, data []byte) error {
	tmp, err := os.CreateTemp(dir, "replay-*.tmp")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		_ = os.Remove(tmpName)
		return err
	}
	if err := tmp.Close(); err != nil {
		_ = os.Remove(tmpName)
		return err
	}
	if err := os.Rename(tmpName, target); err != nil {
		_ = os.Remove(tmpName)
		return err
	}
	return nil
}

func loadOrParseReplayFile(path string, meta replaySourceMeta, hasMeta bool) (pubgtelemetry.Replay, error) {
	cacheRoot, _ := os.UserCacheDir()
	if hasMeta {
		if cached, ok := loadReplayDiskCache(cacheRoot, meta); ok {
			return cached, nil
		}
	}
	f, err := os.Open(path)
	if err != nil {
		return pubgtelemetry.Replay{}, err
	}
	defer func() { _ = f.Close() }()
	replay, err := pubgtelemetry.ParseReplay(f)
	if err != nil {
		return pubgtelemetry.Replay{}, err
	}
	if hasMeta {
		saveReplayDiskCache(cacheRoot, meta, replay)
	}
	return replay, nil
}

func loadOrFetchReplay(ctx context.Context, matchID string, meta replaySourceMeta) (pubgtelemetry.Replay, error) {
	cacheRoot, _ := os.UserCacheDir()
	if cached, ok := loadReplayDiskCache(cacheRoot, meta); ok {
		return cached, nil
	}
	replay, err := fetchAndParseReplay(ctx, matchID)
	if err != nil {
		return pubgtelemetry.Replay{}, err
	}
	saveReplayDiskCache(cacheRoot, meta, replay)
	return replay, nil
}

func (a *app) tryApplyCachedReplay(id string, key replayLRUKey) bool {
	hit := globalReplayLRU.get(key)
	if hit == nil {
		return false
	}
	m := &a.review.map3d
	m.cancelReplay()
	m.replayGen++
	m.replayLoading = false
	m.replayLoadID = id
	m.replayErr = ""
	m.loaded = cloneLoadedReplay(id, hit)
	m.resetTracksForReload()
	m.camera.reset(initialReplayTarget(m.loaded, m.atlas))
	a.ensureMap3DWorld()
	a.notifyMap3D()
	a.notifyReview()
	return true
}
