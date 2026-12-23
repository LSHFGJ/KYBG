//go:build windows

package desktop

import (
	"context"
	"errors"
	"io"
	"path/filepath"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"github.com/egoist/mygo"
)

type map3dLoadedReplay struct {
	recordingID       string
	replay            *pubgtelemetry.Replay
	sampler           *map3d.Sampler
	trackPoints       []map3d.TrackPoint
	playerID          string
	duration          time.Duration
	mapName           string
	timelinePhases    []timelineSpan
	timelineMarkers   []timelineMarker
	timelineTeamLanes []timelineLane
}

func (a *app) ensureMap3DReplay() {
	id := a.review.selected.ID
	if !a.review.map3d.needsReplayLoad(id) {
		return
	}
	if path := a.map3dCfg.TelemetryPaths[id]; path != "" {
		a.startMap3DReplayFile(id, path)
		return
	}
	if matchID := pubgmatchid.Normalize(a.review.data.MatchID); matchID != "" {
		a.startMap3DReplayFetch(id, matchID)
	}
}

func (m *map3dState) needsReplayLoad(id string) bool {
	if id == "" || m.mode == map3dModeVideo {
		return false
	}
	if m.loaded != nil && m.loaded.recordingID == id {
		return false
	}
	return m.replayLoadID != id || (!m.replayLoading && m.replayErr == "")
}

func (a *app) startMap3DReplayFile(id, path string) {
	meta, hasMeta := localReplayMeta(path)
	lruKey := replayLRUKeyFor(meta, a.preferredMap3DPlayer())
	if hasMeta && a.tryApplyCachedReplay(id, lruKey) {
		return
	}
	a.startMap3DReplayWorker(id, lruKey, func(context.Context) (pubgtelemetry.Replay, error) {
		return loadOrParseReplayFile(path, meta, hasMeta)
	})
}

func (a *app) startMap3DReplayFetch(id, matchID string) {
	meta := matchReplayMeta(matchID)
	lruKey := replayLRUKeyFor(meta, a.preferredMap3DPlayer())
	if a.tryApplyCachedReplay(id, lruKey) {
		return
	}
	a.startMap3DReplayWorker(id, lruKey, func(ctx context.Context) (pubgtelemetry.Replay, error) {
		return loadOrFetchReplay(ctx, matchID, meta)
	})
}

func fetchAndParseReplay(ctx context.Context, matchID string) (pubgtelemetry.Replay, error) {
	fetchCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	reader, writer := io.Pipe()
	done := make(chan error, 1)
	go func() {
		err := pubgapi.Fetch(fetchCtx, matchID, writer)
		_ = writer.CloseWithError(err)
		done <- err
	}()
	replay, parseErr := pubgtelemetry.ParseReplay(reader)
	_ = reader.Close()
	fetchErr := <-done
	if parseErr != nil && (fetchErr == nil || errors.Is(fetchErr, pubgapi.ErrWriteFailed)) {
		return pubgtelemetry.Replay{}, parseErr
	}
	if fetchErr != nil {
		return pubgtelemetry.Replay{}, fetchErr
	}
	return replay, nil
}

func (a *app) startMap3DReplayWorker(id string, lruKey replayLRUKey, loader func(context.Context) (pubgtelemetry.Replay, error)) {
	m := &a.review.map3d
	m.cancelReplay()
	ctx, cancel := context.WithCancel(a.review.ctx)
	m.replayCancel = cancel
	m.replayGen++
	gen := m.replayGen
	m.replayLoading = true
	m.replayLoadID = id
	m.replayErr = ""
	preferredPlayer := lruKey.preferredPlayer

	go func() {
		replay, err := loader(ctx)
		if err != nil {
			a.finishMap3DReplayError(ctx, gen, id, err)
			return
		}
		loaded := buildMap3DLoadedReplay(id, replay, preferredPlayer)
		if ctx.Err() == nil {
			globalReplayLRU.put(lruKey, loaded)
		}
		a.finishMap3DReplaySuccess(ctx, gen, loaded)
	}()
}

func (a *app) finishMap3DReplayError(ctx context.Context, gen uint64, id string, err error) {
	a.postUI(func() {
		m := &a.review.map3d
		if ctx.Err() != nil || m.replayGen != gen || a.review.selected.ID != id {
			return
		}
		m.replayLoading = false
		m.replayErr = err.Error()
		a.notifyMap3D()
	})
}

func (a *app) finishMap3DReplaySuccess(ctx context.Context, gen uint64, loaded *map3dLoadedReplay) {
	a.postUI(func() {
		m := &a.review.map3d
		if ctx.Err() != nil || m.replayGen != gen || a.review.selected.ID != loaded.recordingID {
			return
		}
		m.replayLoading = false
		m.replayErr = ""
		m.loaded = loaded
		m.resetTracksForReload()
		m.camera.reset(initialReplayTarget(loaded, m.atlas))
		a.ensureMap3DWorld()
		a.notifyMap3D()
		a.notifyReview()
	})
}

func (a *app) preferredMap3DPlayer() string {
	if p := strings.TrimSpace(a.review.data.Player); p != "" {
		return p
	}
	return strings.TrimSpace(a.review.player)
}

func buildMap3DLoadedReplay(id string, replay pubgtelemetry.Replay, preferredPlayer string) *map3dLoadedReplay {
	sampler := map3d.NewSampler(replay)
	playerID := resolveReplayPlayerID(&replay, preferredPlayer)
	var duration time.Duration
	if replay.Match.End.After(replay.Match.Start) {
		duration = replay.Match.End.Sub(replay.Match.Start)
	}
	loaded := &map3dLoadedReplay{
		recordingID: id,
		replay:      &replay,
		sampler:     sampler,
		trackPoints: sampler.TrackPointsFor(playerID),
		playerID:    playerID,
		duration:    duration,
		mapName:     replay.Match.Map,
	}
	if duration > 0 {
		loaded.timelinePhases = extractZonePhaseSpans(loaded.replay.Zones, loaded.replay.Match.Start, duration)
		loaded.timelineMarkers = extractReplayTimelineMarkers(loaded.replay, playerID, duration)
		loaded.timelineTeamLanes = extractTeamTimelineLanes(loaded.replay, playerID, duration)
	}
	return loaded
}

func resolveReplayPlayerID(replay *pubgtelemetry.Replay, preferredName string) string {
	if replay == nil {
		return ""
	}
	if id := matchPlayerByNameOrID(replay, preferredName); id != "" {
		return id
	}
	for _, p := range replay.Match.Players {
		if len(replay.Tracks[p.ID]) > 0 {
			return p.ID
		}
	}
	if len(replay.Match.Players) > 0 {
		return replay.Match.Players[0].ID
	}
	return ""
}

func matchPlayerByNameOrID(replay *pubgtelemetry.Replay, preferredName string) string {
	name := strings.TrimSpace(preferredName)
	if name == "" {
		return ""
	}
	for _, p := range replay.Match.Players {
		if strings.EqualFold(p.Name, name) || p.ID == name {
			return p.ID
		}
	}
	for id, p := range replay.Players {
		if strings.EqualFold(p.Name, name) || id == name {
			return id
		}
	}
	return ""
}

func initialReplayTarget(loaded *map3dLoadedReplay, atlas *map3d.Atlas) [3]float64 {
	if loaded != nil && loaded.sampler != nil && loaded.playerID != "" {
		if sample, ok := loaded.sampler.Sample(loaded.playerID, 0); ok {
			return float3Target(sample.World)
		}
		for _, pos := range loaded.replay.Tracks[loaded.playerID] {
			if world, ok := map3d.ToWorld(pos.Location); ok && !pos.Missing {
				return float3Target(world)
			}
		}
	}
	if atlas != nil {
		return [3]float64{
			float64(atlas.Bounds[0]+atlas.Bounds[3]) / 2,
			float64(atlas.Bounds[1]+atlas.Bounds[4]) / 2,
			float64(atlas.Bounds[2]+atlas.Bounds[5]) / 2,
		}
	}
	return [3]float64{4080, 0, 4080}
}

func float3Target(v [3]float32) [3]float64 {
	return [3]float64{float64(v[0]), float64(v[1]), float64(v[2])}
}

func (a *app) browseMap3DTelemetryJSON() {
	m := &a.review.map3d
	id := a.review.selected.ID
	if id == "" || m.browsingJSON {
		return
	}
	m.browsingJSON = true
	ctx := a.review.ctx
	go func() {
		paths, err := mygo.Dialog.Open(mygo.OpenDialogOptions{
			Parent: a.window,
			Title:  map3dLoadJSONDialogTitle,
			Filters: []mygo.FileFilter{{
				Name:       map3dJSONFilterName,
				Extensions: []string{"json"},
			}},
		})
		a.postUI(func() {
			state := &a.review.map3d
			state.browsingJSON = false
			if ctx.Err() != nil || err != nil || len(paths) == 0 {
				a.notifyMap3D()
				return
			}
			chosen := filepath.Clean(paths[0])
			if a.map3dCfg.recordTelemetryPath(id, chosen) {
				_ = saveMap3DConfig(a.map3dCfg)
			}
			if a.review.selected.ID == id {
				a.invalidateMap3DReplay(id)
				a.startMap3DReplayFile(id, chosen)
				a.notifyMap3D()
			}
		})
	}()
}

func (a *app) invalidateMap3DReplay(id string) {
	m := &a.review.map3d
	if m.replayLoadID == id {
		m.cancelReplay()
		m.replayLoading = false
		m.replayLoadID = ""
		m.replayErr = ""
	}
	if m.loaded != nil && m.loaded.recordingID == id {
		m.loaded = nil
		m.resetTracksForReload()
	}
}
