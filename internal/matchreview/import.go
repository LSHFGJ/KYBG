package matchreview

import (
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/mp4timeline"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

const (
	recordingClockTolerance = 15 * time.Second
	legacyOpeningWindow     = 5 * time.Minute
	maxTelemetryBytes       = 64 << 20
)

func prepareReview(ctx context.Context, recording recordinglibrary.Recording, source ImportSource) (savedReview, error) {
	match, err := importMatch(ctx, source)
	if err != nil {
		return savedReview{}, err
	}
	duration, err := mediaDuration(recording)
	if err != nil {
		return savedReview{}, err
	}
	if !matchesRecording(recording, match, duration) {
		return savedReview{}, ErrMatch
	}
	player, err := selectPlayer(match.Players, source.Player)
	if err != nil {
		return savedReview{}, err
	}
	entries := entriesFor(match, player)
	saved := savedReview{
		Version:  currentVersion,
		MatchID:  pubgmatchid.Normalize(match.ID),
		Player:   player.Name,
		Start:    match.Start,
		Duration: duration,
		Events:   entries,
	}
	saved.FrameOriginUnixNano = validatedAutoOrigin(recording, match, saved)
	return saved, nil
}

func importMatch(ctx context.Context, source ImportSource) (pubgtelemetry.Match, error) {
	path, id := strings.TrimSpace(source.Path), strings.TrimSpace(source.MatchID)
	switch {
	case path != "" && id == "":
		return readLocalMatch(path)
	case path == "" && id != "":
		return readOfficialMatch(ctx, id)
	default:
		return pubgtelemetry.Match{}, ErrSource
	}
}

func readLocalMatch(path string) (pubgtelemetry.Match, error) {
	if !filepath.IsAbs(path) {
		return pubgtelemetry.Match{}, ErrSource
	}
	if info, err := os.Stat(path); err != nil || !info.Mode().IsRegular() || info.Size() > maxTelemetryBytes {
		return pubgtelemetry.Match{}, ErrTelemetry
	}
	file, err := os.Open(path)
	if err != nil {
		return pubgtelemetry.Match{}, ErrTelemetry
	}
	defer func() { _ = file.Close() }()
	return parseTelemetry(file)
}

func parseTelemetry(source io.Reader) (pubgtelemetry.Match, error) {
	match, err := pubgtelemetry.Parse(source)
	if err != nil {
		return pubgtelemetry.Match{}, ErrTelemetry
	}
	return match, nil
}

func readOfficialMatch(ctx context.Context, id string) (pubgtelemetry.Match, error) {
	if id = pubgmatchid.Normalize(id); id == "" {
		return pubgtelemetry.Match{}, ErrSource
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	reader, writer := io.Pipe()
	done := make(chan error, 1)
	go func() {
		err := pubgapi.Fetch(ctx, id, writer)
		_ = writer.CloseWithError(err)
		done <- err
	}()
	match, parseErr := parseTelemetry(reader)
	_ = reader.Close()
	fetchErr := <-done
	if parseErr != nil && (fetchErr == nil || errors.Is(fetchErr, pubgapi.ErrWriteFailed)) {
		return pubgtelemetry.Match{}, parseErr
	}
	if fetchErr != nil {
		return pubgtelemetry.Match{}, fetchErr
	}
	if pubgmatchid.Normalize(match.ID) != id {
		return pubgtelemetry.Match{}, ErrMatch
	}
	match.ID = id
	return match, nil
}

func mediaDuration(recording recordinglibrary.Recording) (time.Duration, error) {
	file, err := os.Open(recording.Path)
	if err != nil {
		return 0, ErrMedia
	}
	defer func() { _ = file.Close() }()
	info, err := file.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Size() <= 0 || uint64(info.Size()) != recording.Size {
		return 0, ErrMedia
	}
	duration, err := mp4timeline.Duration(file, info.Size())
	if err != nil {
		return 0, ErrMedia
	}
	return duration, nil
}

func matchesRecording(recording recordinglibrary.Recording, match pubgtelemetry.Match, duration time.Duration) bool {
	if !recording.Match || recording.Start.IsZero() || match.Map == "" || !match.End.After(match.Start) {
		return false
	}
	if !matchesIdentity(recording, match) {
		return false
	}
	if recording.MatchID == "" && match.Start.After(recording.Start.Add(legacyOpeningWindow)) {
		return false
	}
	recordedUntil := recording.Start.Add(duration)
	return match.Start.Before(recordedUntil) &&
		!match.Start.Before(recording.Start.Add(-recordingClockTolerance)) &&
		match.End.After(recording.Start)
}

func matchesIdentity(recording recordinglibrary.Recording, match pubgtelemetry.Match) bool {
	if recording.Map != "" && !strings.EqualFold(match.Map, recording.Map) {
		return false
	}
	if recording.MatchID == "" {
		return true
	}
	recMatchID := pubgmatchid.Normalize(recording.MatchID)
	return recMatchID != "" && pubgmatchid.Normalize(match.ID) == recMatchID
}

func validatedAutoOrigin(recording recordinglibrary.Recording, match pubgtelemetry.Match, saved savedReview) int64 {
	recMatchID := pubgmatchid.Normalize(recording.MatchID)
	if recMatchID == "" || pubgmatchid.Normalize(match.ID) != recMatchID || recording.FrameOriginUnixNano <= 0 {
		return 0
	}
	origin := time.Unix(0, recording.FrameOriginUnixNano).UTC()
	start := recording.Start.Round(0)
	if !isPlausibleClock(start) || !isPlausibleClock(origin) {
		return 0
	}
	delta := origin.Sub(start)
	if delta < -recordingClockTolerance || delta > recordingClockTolerance {
		return 0
	}
	if !match.End.After(origin) || !saved.validAutoOrigin(origin) {
		return 0
	}
	return origin.UnixNano()
}
