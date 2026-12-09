package matchreview

import (
	"errors"
	"slices"
	"time"

	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/timelinealign"
)

const maxAutoDuration = 365 * 24 * time.Hour

var (
	minPlausibleClock = time.Date(2017, 1, 1, 0, 0, 0, 0, time.UTC)
	maxPlausibleClock = time.Date(2100, 1, 1, 0, 0, 0, 0, time.UTC)
)

// Align saves two independently identified frame positions for an imported match.
func (s *Service) Align(id string, anchors [2]Anchor) (Review, error) {
	lib, err := s.open()
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	saved, previous, err := load(lib, id)
	if err != nil {
		return Review{}, err
	}
	if _, err := saved.mapping(anchors[:]); err != nil {
		return Review{}, err
	}
	saved.Version = currentVersion
	saved.Anchors = anchors[:]
	return save(lib, id, reviewChange{previous: previous, data: saved})
}

// UseAutomaticAlignment drops manual anchors when a saved clock origin still
// aligns the review, and keeps them untouched when it does not.
func (s *Service) UseAutomaticAlignment(id string) (Review, error) {
	lib, err := s.open()
	if err != nil {
		return Review{}, err
	}
	defer func() { _ = lib.Close() }()
	saved, previous, err := load(lib, id)
	if err != nil {
		return Review{}, err
	}
	if len(saved.Anchors) == 0 {
		return Review{}, ErrAutomatic
	}
	if _, ok := saved.autoOrigin(); !ok {
		return Review{}, ErrAutomatic
	}
	saved.Anchors = nil
	return save(lib, id, reviewChange{previous: previous, data: saved})
}

// Position resolves an aligned event against a currently owned recording.
func (s *Service) Position(id, eventID string) (Seek, error) {
	lib, err := s.open()
	if err != nil {
		return Seek{}, err
	}
	defer func() { _ = lib.Close() }()
	saved, _, err := load(lib, id)
	if err != nil {
		return Seek{}, err
	}
	pos, err := saved.position(eventID)
	if err != nil {
		return Seek{}, err
	}
	recording, err := lib.Recording(id)
	if err != nil {
		return Seek{}, err
	}
	return Seek{Path: recording.Path, Position: pos}, nil
}

func (s savedReview) view() Review {
	view := Review{MatchID: s.MatchID, Player: s.Player, Duration: s.Duration, Anchors: slices.Clone(s.Anchors)}
	origin, automatic := s.autoOrigin()
	view.AutomaticAvailable = automatic
	if len(s.Anchors) > 0 {
		mapping, err := s.mapping(s.Anchors)
		for _, event := range s.Events {
			pos, ok := mapping.Position(event.At)
			view.Events = append(view.Events, Event{
				ID: event.ID, Label: event.Label, GameTime: event.At.Sub(s.Start),
				VideoTime: pos, Seekable: err == nil && ok && pos < s.Duration,
			})
		}
		return view
	}
	if automatic {
		view.Automatic = true
		for _, event := range s.Events {
			pos, seekable := s.autoEventPosition(origin, event.At)
			view.Events = append(view.Events, Event{
				ID: event.ID, Label: event.Label, GameTime: event.At.Sub(s.Start),
				VideoTime: pos, Seekable: seekable,
			})
		}
		return view
	}
	for _, event := range s.Events {
		view.Events = append(view.Events, Event{
			ID: event.ID, Label: event.Label, GameTime: event.At.Sub(s.Start),
		})
	}
	return view
}

func (s savedReview) position(id string) (time.Duration, error) {
	event, found := s.event(id)
	if !found {
		return 0, ErrPosition
	}
	if len(s.Anchors) > 0 {
		mapping, err := s.mapping(s.Anchors)
		if err != nil {
			return 0, ErrPosition
		}
		pos, ok := mapping.Position(event.At)
		if !ok || pos >= s.Duration {
			return 0, ErrPosition
		}
		return pos, nil
	}
	origin, ok := s.autoOrigin()
	if !ok {
		return 0, ErrPosition
	}
	pos, ok := s.autoEventPosition(origin, event.At)
	if !ok {
		return 0, ErrPosition
	}
	return pos, nil
}

func (s savedReview) autoOrigin() (time.Time, bool) {
	if s.FrameOriginUnixNano <= 0 {
		return time.Time{}, false
	}
	origin := time.Unix(0, s.FrameOriginUnixNano).UTC()
	if !s.validAutoOrigin(origin) {
		return time.Time{}, false
	}
	return origin, true
}

func isPlausibleClock(t time.Time) bool {
	return !t.IsZero() && !t.Before(minPlausibleClock) && t.Before(maxPlausibleClock)
}

func (s savedReview) validAutoOrigin(origin time.Time) bool {
	if pubgmatchid.Normalize(s.MatchID) == "" || !isPlausibleClock(origin) || !isPlausibleClock(s.Start) {
		return false
	}
	if s.Duration <= 0 || s.Duration > maxAutoDuration {
		return false
	}
	if s.Start.Before(origin.Add(-recordingClockTolerance)) || !s.Start.Before(origin.Add(s.Duration)) {
		return false
	}
	return s.hasAutoSeekableEvent(origin)
}

func (s savedReview) hasAutoSeekableEvent(origin time.Time) bool {
	for _, event := range s.Events {
		if _, ok := s.autoEventPosition(origin, event.At); ok {
			return true
		}
	}
	return false
}

func (s savedReview) autoEventPosition(origin, at time.Time) (time.Duration, bool) {
	if !isPlausibleClock(origin) || s.Duration <= 0 || s.Duration > maxAutoDuration || at.IsZero() {
		return 0, false
	}
	at = at.Round(0)
	origin = origin.Round(0)
	if at.Before(origin) || !at.Before(origin.Add(s.Duration)) {
		return 0, false
	}
	return at.Sub(origin), true
}

func (s savedReview) mapping(anchors []Anchor) (timelinealign.Alignment, error) {
	if len(anchors) != 2 || anchors[0].EventID == anchors[1].EventID {
		return timelinealign.Alignment{}, ErrAnchor
	}
	first, err := s.timedAnchor(anchors[0])
	if err != nil {
		return timelinealign.Alignment{}, err
	}
	second, err := s.timedAnchor(anchors[1])
	if err != nil {
		return timelinealign.Alignment{}, err
	}
	if second.Event.Before(first.Event) {
		first, second = second, first
	}
	mapping, err := timelinealign.Align(first, second, s.Duration)
	if err != nil {
		return timelinealign.Alignment{}, errors.Join(ErrAnchor, err)
	}
	return mapping, nil
}

func (s savedReview) timedAnchor(anchor Anchor) (timelinealign.Anchor, error) {
	event, found := s.event(anchor.EventID)
	if !found || anchor.Position >= s.Duration {
		return timelinealign.Anchor{}, ErrAnchor
	}
	return timelinealign.Anchor{Event: event.At, Position: anchor.Position}, nil
}

func (s savedReview) event(id string) (savedEvent, bool) {
	for _, event := range s.Events {
		if event.ID == id {
			return event, true
		}
	}
	return savedEvent{}, false
}
