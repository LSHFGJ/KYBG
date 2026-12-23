package map3d

import (
	"maps"
	"os"
	"sync"
)

const (
	minCachedAtlasTiles = 16
	maxAtlasCacheSize   = 32
)

type atlasCacheKey struct {
	root    string
	slug    string
	variant string
}

type atlasCacheEntry struct {
	size        int64
	modTimeNano int64
	atlas       *Atlas
}

var (
	atlasCacheMu sync.Mutex
	atlasCache   = make(map[atlasCacheKey]atlasCacheEntry)
)

func manifestStat(dir *os.Root) (size, modTimeNano int64, ok bool) {
	info, err := dir.Lstat(manifestName)
	if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || info.Size() > maxManifestBytes {
		return 0, 0, false
	}
	return info.Size(), info.ModTime().UnixNano(), true
}

func cloneAtlas(a *Atlas) *Atlas {
	if a == nil {
		return nil
	}
	cp := *a
	cp.Tiles = maps.Clone(a.Tiles)
	return &cp
}

func lookupAtlasCache(key atlasCacheKey, size, modTimeNano int64) *Atlas {
	atlasCacheMu.Lock()
	defer atlasCacheMu.Unlock()
	entry, ok := atlasCache[key]
	if !ok || entry.size != size || entry.modTimeNano != modTimeNano {
		return nil
	}
	return cloneAtlas(entry.atlas)
}

func storeAtlasCache(key atlasCacheKey, size, modTimeNano int64, a *Atlas) {
	if a == nil || len(a.Tiles) < minCachedAtlasTiles {
		return
	}
	atlasCacheMu.Lock()
	defer atlasCacheMu.Unlock()
	if len(atlasCache) >= maxAtlasCacheSize {
		clear(atlasCache)
	}
	atlasCache[key] = atlasCacheEntry{
		size:        size,
		modTimeNano: modTimeNano,
		atlas:       cloneAtlas(a),
	}
}
