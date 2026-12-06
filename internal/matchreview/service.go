package matchreview

import (
	"context"
	"encoding/json"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

const (
	minVersion     = 1
	currentVersion = 2
)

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
func (s *Service) Import(ctx context.Context, id string, source ImportSource) (Review, error) {
	lib, err := s.open()
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	recording, err := lib.Recording(id)
	if err != nil {
		return Review{}, err
	}
	previous, err := lib.LoadReview(id)
	if err != nil {
		return Review{}, err
	}
	saved, err := prepareReview(ctx, recording, source)
	if err != nil {
		return Review{}, err
	}
	return save(lib, id, reviewChange{previous: previous, data: saved})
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
	var saved savedReview
	if err := json.Unmarshal(data, &saved); err != nil || !saved.valid() {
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
