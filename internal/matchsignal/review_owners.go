package matchsignal

import (
	"bytes"
	"context"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
)

const maxOwnerNameRunes = 64

// ReplayOwner identifies the recorded player for a canonical Steam match replay.
type ReplayOwner struct {
	MatchID        string
	Player         string
	SteamOwnerHash string
}

type replayOwnerMetadata struct {
	Live            *bool           `json:"bIsLive"`
	Incomplete      json.RawMessage `json:"bIncomplete"`
	Clip            json.RawMessage `json:"bIsClip"`
	ServerRecording json.RawMessage `json:"bIsServerRecording"`
	ServerReplay    json.RawMessage `json:"bIsServerReplay"`
	Length          float64         `json:"LengthInMS"`
	RecordUser      string          `json:"RecordUserNickName"`
	RecordUserID    string          `json:"RecordUserId"`
}

type ownerCandidate struct {
	matchID        string
	dirName        string
	player         string
	steamOwnerHash string
	modTime        time.Time
}

// ScanReplayOwners scans an explicitly configured absolute Demos root for
// complete, non-live Steam replay directories and returns unique match owners
// ordered newest-first. Matches with conflicting owners are suppressed.
func ScanReplayOwners(ctx context.Context, root string) []ReplayOwner {
	if isCtxDone(ctx) || root == "" || !filepath.IsAbs(root) {
		return nil
	}
	dirs, err := os.ReadDir(root)
	if err != nil {
		return nil
	}
	candidates := collectOwnerCandidates(ctx, root, dirs)
	if isCtxDone(ctx) {
		return nil
	}
	return resolveOwnerCandidates(candidates)
}

func isCtxDone(ctx context.Context) bool {
	return ctx != nil && ctx.Err() != nil
}

func collectOwnerCandidates(ctx context.Context, root string, dirs []os.DirEntry) []ownerCandidate {
	var candidates []ownerCandidate
	for _, dir := range dirs {
		if isCtxDone(ctx) {
			return nil
		}
		if candidate, ok := scanDirOwner(root, dir); ok {
			candidates = append(candidates, candidate)
		}
	}
	return candidates
}

func scanDirOwner(root string, dir os.DirEntry) (ownerCandidate, bool) {
	if !dir.IsDir() {
		return ownerCandidate{}, false
	}
	matchID := pubgmatchid.FromReplayName(dir.Name())
	if matchID == "" {
		return ownerCandidate{}, false
	}
	return readOwnerCandidate(root, dir.Name(), matchID)
}

func readOwnerCandidate(root, dirName, matchID string) (ownerCandidate, bool) {
	path := filepath.Join(root, dirName, "PUBG.replayinfo")
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || info.Size() > maxMetadataSize {
		return ownerCandidate{}, false
	}
	data, ok := readStable(path, info)
	if !ok {
		return ownerCandidate{}, false
	}
	payload, ok := jsonPayload(data)
	if !ok {
		return ownerCandidate{}, false
	}
	var outer replayOwnerMetadata
	if json.NewDecoder(bytes.NewReader(payload)).Decode(&outer) != nil {
		return ownerCandidate{}, false
	}
	if !isCompleteReplayOwnerMeta(outer) {
		return ownerCandidate{}, false
	}
	player, ok := sanitizeOwnerName(outer.RecordUser)
	if !ok {
		return ownerCandidate{}, false
	}
	return ownerCandidate{
		matchID:        matchID,
		dirName:        dirName,
		player:         player,
		steamOwnerHash: resolveSteamOwnerHash(dirName, outer.RecordUserID),
		modTime:        info.ModTime(),
	}, true
}

func resolveSteamOwnerHash(dirName, recordUserID string) string {
	_, suffix, hasUser := strings.Cut(dirName, "__USER__")
	if !hasUser || !isHex32(recordUserID) || !strings.EqualFold(recordUserID, suffix) {
		return ""
	}
	return strings.ToLower(recordUserID)
}

func isHex32(s string) bool {
	if len(s) != 32 {
		return false
	}
	for i := 0; i < len(s); i++ {
		if !isHexByte(s[i]) {
			return false
		}
	}
	return true
}

func isHexByte(ch byte) bool {
	return (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f') || (ch >= 'A' && ch <= 'F')
}

func isCompleteReplayOwnerMeta(outer replayOwnerMetadata) bool {
	if outer.Live == nil || *outer.Live {
		return false
	}
	if math.IsNaN(outer.Length) || math.IsInf(outer.Length, 0) || outer.Length <= 0 {
		return false
	}
	for _, raw := range []json.RawMessage{
		outer.Incomplete,
		outer.Clip,
		outer.ServerRecording,
		outer.ServerReplay,
	} {
		flag, ok := optionalBool(raw)
		if !ok || (flag != nil && *flag) {
			return false
		}
	}
	return true
}

func sanitizeOwnerName(raw string) (string, bool) {
	name := strings.TrimSpace(raw)
	if name == "" || !utf8.ValidString(name) {
		return "", false
	}
	if utf8.RuneCountInString(name) > maxOwnerNameRunes {
		return "", false
	}
	for _, r := range name {
		if unicode.IsControl(r) {
			return "", false
		}
	}
	return name, true
}

func resolveOwnerCandidates(candidates []ownerCandidate) []ReplayOwner {
	if len(candidates) == 0 {
		return nil
	}
	// Sort newest-first with deterministic tie-breakers so case-insensitive
	// deduplication picks a stable representative.
	sort.Slice(candidates, func(i, j int) bool {
		return candidateBefore(candidates[i], candidates[j])
	})
	winners := dedupeOwnerCandidates(candidates)
	if len(winners) == 0 {
		return nil
	}
	sort.Slice(winners, func(i, j int) bool {
		return candidateBefore(winners[i], winners[j])
	})
	owners := make([]ReplayOwner, len(winners))
	for i, w := range winners {
		owners[i] = ReplayOwner{
			MatchID:        w.matchID,
			Player:         w.player,
			SteamOwnerHash: w.steamOwnerHash,
		}
	}
	return owners
}

func candidateBefore(a, b ownerCandidate) bool {
	if !a.modTime.Equal(b.modTime) {
		return a.modTime.After(b.modTime)
	}
	if a.matchID != b.matchID {
		return a.matchID < b.matchID
	}
	return a.dirName < b.dirName
}

type matchOwnerState struct {
	winner       ownerCandidate
	ambiguous    bool
	hashConflict bool
}

func dedupeOwnerCandidates(candidates []ownerCandidate) []ownerCandidate {
	byMatch := make(map[string]*matchOwnerState, len(candidates))
	for _, c := range candidates {
		state, exists := byMatch[c.matchID]
		if !exists {
			byMatch[c.matchID] = &matchOwnerState{winner: c}
			continue
		}
		if state.ambiguous {
			continue
		}
		if !strings.EqualFold(state.winner.player, c.player) {
			state.ambiguous = true
			continue
		}
		mergeOwnerHash(state, c.steamOwnerHash)
	}
	winners := make([]ownerCandidate, 0, len(byMatch))
	for _, state := range byMatch {
		if !state.ambiguous {
			winners = append(winners, state.winner)
		}
	}
	return winners
}

func mergeOwnerHash(state *matchOwnerState, hash string) {
	if state.hashConflict || hash == "" {
		return
	}
	if state.winner.steamOwnerHash == "" {
		state.winner.steamOwnerHash = hash
		return
	}
	if state.winner.steamOwnerHash != hash {
		state.hashConflict = true
		state.winner.steamOwnerHash = ""
	}
}
