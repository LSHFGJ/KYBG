package matchreview

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

const (
	minVersion     = 1
	currentVersion = 2
)

// ErrDetectedMatch rejects an import that contradicts the recording's detected
// Steam match identity.
var ErrDetectedMatch = errors.New("this recording's detected Steam match cannot be imported this way")

// prepareImport is replaced in tests to read a source without network access.
var prepareImport = prepareReview

type Service struct {
	root string
}

type savedReview struct {
	Version             int           `json:"version"`
	MatchID             string        `json:"matchId,omitempty"`
	Player              string        `json:"player"`
	Start               time.Time     `json:"start"`
	Duration            time.Duration `json:"duration"`
	FrameOriginUnixNano int64         `json:"frameOriginUnixNano,omitempty"`
	Events              []savedEvent  `json:"events"`
	Anchors             []Anchor      `json:"anchors,omitempty"`
}

type savedEvent struct {
	ID    string    `json:"id"`
	Label string    `json:"label"`
	At    time.Time `json:"at"`
}

// New opens reviews from the same managed recording library used by the recorder.
func New(root string) *Service {
	return &Service{root: root}
}

func (s *Service) open() (*recordinglibrary.Library, error) {
	return recordinglibrary.Open(recordinglibrary.Options{Root: s.root})
}

// Recordings returns playable recordings from the library.
func (s *Service) Recordings() ([]recordinglibrary.Recording, error) {
	lib, err := s.open()
	if err != nil {
		return nil, err
	}
	defer func() { _ = lib.Close() }()
	return lib.Recordings()
}

// Load loads the reviewed event data for the selected recording.
func (s *Service) Load(id string) (Review, error) {
	lib, err := s.open()
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	saved, _, err := load(lib, id)
	if err != nil {
		return Review{}, err
	}
	return saved.view(), nil
}

// Import reads a selected source and saves a new, initially unaligned review.
// Callers that act on a managed recording should prefer ImportManual or
// ImportDetected; this generic contract remains for local telemetry callers.
func (s *Service) Import(ctx context.Context, id string, source ImportSource) (Review, error) {
	lib, recording, err := s.openRecording(id)
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	previous, err := lib.LoadReview(id)
	if err != nil {
		return Review{}, err
	}
	job := importJob{id: id, recording: recording, source: source, previous: previous}
	return s.performImport(ctx, lib, job)
}

// ImportManual reads a manually selected source. Recordings whose Steam match
// was detected automatically must use ImportDetected instead.
func (s *Service) ImportManual(ctx context.Context, id string, source ImportSource) (Review, error) {
	lib, recording, err := s.openRecording(id)
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	if !CanImportManually(recording) {
		return Review{}, ErrDetectedMatch
	}
	previous, err := lib.LoadReview(id)
	if err != nil {
		return Review{}, err
	}
	job := importJob{id: id, recording: recording, source: source, previous: previous}
	return s.performImport(ctx, lib, job)
}

// ImportDetected keeps an already valid review and otherwise reads the
// recording's persisted Steam match UUID for the given detected player.
func (s *Service) ImportDetected(ctx context.Context, id, player string) (Review, error) {
	lib, recording, err := s.openRecording(id)
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	matchID := detectedMatchID(recording)
	if matchID == "" {
		return Review{}, ErrDetectedMatch
	}
	previous, err := lib.LoadReview(id)
	if err != nil {
		return Review{}, err
	}
	if saved, ok := savedReviewFrom(previous); ok {
		return saved.view(), nil
	}
	source := ImportSource{MatchID: matchID, Player: player}
	job := importJob{id: id, recording: recording, source: source, previous: previous}
	return s.performImport(ctx, lib, job)
}

// CanImportManually reports whether the recording still needs a manually
// selected telemetry source instead of its detected Steam match.
func CanImportManually(recording recordinglibrary.Recording) bool {
	return detectedMatchID(recording) == ""
}

func detectedMatchID(recording recordinglibrary.Recording) string {
	if !recording.Match {
		return ""
	}
	return pubgmatchid.Normalize(recording.MatchID)
}

func (s *Service) openRecording(id string) (*recordinglibrary.Library, recordinglibrary.Recording, error) {
	lib, err := s.open()
	if err != nil {
		return nil, recordinglibrary.Recording{}, err
	}
	recording, err := lib.Recording(id)
	if err != nil {
		_ = lib.Close()
		return nil, recordinglibrary.Recording{}, err
	}
	return lib, recording, nil
}

type importJob struct {
	id        string
	recording recordinglibrary.Recording
	source    ImportSource
	previous  []byte
}

func (s *Service) performImport(ctx context.Context, lib *recordinglibrary.Library, job importJob) (Review, error) {
	saved, err := prepareImport(ctx, job.recording, job.source)
	if err != nil {
		return Review{}, err
	}
	change := reviewChange{previous: job.previous, data: saved}
	return save(lib, job.id, change)
}

func savedReviewFrom(data []byte) (savedReview, bool) {
	if len(data) == 0 {
		return savedReview{}, false
	}
	var saved savedReview
	if err := json.Unmarshal(data, &saved); err != nil || !saved.valid() {
		return savedReview{}, false
	}
	return saved, true
}

type reviewChange struct {
	previous []byte
	data     savedReview
}

func load(lib *recordinglibrary.Library, id string) (savedReview, []byte, error) {
	data, err := lib.LoadReview(id)
	if err != nil {
		return savedReview{}, nil, err
	}
	if len(data) == 0 {
		return savedReview{}, nil, ErrNotImported
	}
	saved, ok := savedReviewFrom(data)
	if !ok {
		return savedReview{}, nil, recordinglibrary.ErrInvalidReview
	}
	return saved, data, nil
}

func save(lib *recordinglibrary.Library, id string, change reviewChange) (Review, error) {
	data, err := json.Marshal(change.data)
	if err != nil {
		return Review{}, err
	}
	if len(data) > recordinglibrary.MaxReviewBytes {
		return Review{}, ErrLimit
	}
	err = lib.SaveReview(id, recordinglibrary.ReviewUpdate{Before: change.previous, After: data})
	if err != nil {
		return Review{}, err
	}
	return change.data.view(), nil
}

func (s savedReview) valid() bool {
	if !s.validHeader() || !s.validOriginField() {
		return false
	}
	if len(s.Anchors) == 0 {
		return true
	}
	_, err := s.mapping(s.Anchors)
	return err == nil
}

func (s savedReview) validHeader() bool {
	if s.Version < minVersion || s.Version > currentVersion {
		return false
	}
	if s.Start.IsZero() || s.Duration <= 0 || s.Player == "" || len(s.Events) == 0 {
		return false
	}
	return s.Events[0].ID == "start" && s.Events[0].At.Equal(s.Start)
}

func (s savedReview) validOriginField() bool {
	if s.FrameOriginUnixNano < 0 || (s.Version == 1 && s.FrameOriginUnixNano != 0) {
		return false
	}
	if s.FrameOriginUnixNano == 0 {
		return true
	}
	_, ok := s.autoOrigin()
	return ok
}
